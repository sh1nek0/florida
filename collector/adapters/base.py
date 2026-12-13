from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import re
import time
import tempfile
from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime
from email.utils import parsedate_to_datetime
from pathlib import Path
from urllib.parse import urljoin, urlsplit

import httpx
from bs4 import BeautifulSoup
from filelock import FileLock, Timeout as RateLockTimeout

from collector.schemas import Batch, SourceId, now

log = logging.getLogger(__name__)
USER_AGENT = 'FloridaCollector/0.1 (public sports statistics; respects robots.txt)'


class SourceError(Exception):
    def __init__(self, status: str, message: str, retry_after: float | None = None):
        super().__init__(message)
        self.status = status
        self.retry_after = retry_after


def robots_allowed(text: str, url: str, agent: str = 'FloridaCollector') -> bool:
    """Longest-rule matching, wildcard support; selected product groups only."""
    groups: list[tuple[list[str], list[tuple[str, str]]]] = []
    agents: list[str] = []
    rules: list[tuple[str, str]] = []
    for raw in text.splitlines() + ['User-agent: __end__']:
        line = raw.split('#', 1)[0].strip()
        if ':' not in line:
            continue
        key, value = (part.strip() for part in line.split(':', 1))
        key = key.casefold()
        if key == 'user-agent':
            if rules:
                groups.append((agents, rules))
                agents, rules = [], []
            agents.append(value.casefold())
        elif key in ('allow', 'disallow') and agents and value:
            rules.append((key, value))
    specificity = max((len(x) for a, _ in groups for x in a if x != '*' and x in agent.casefold()), default=0)
    selected = [(a, r) for a, r in groups if any(len(x) == specificity and x != '*' and x in agent.casefold() for x in a)] if specificity else [(a, r) for a, r in groups if '*' in a]
    target = urlsplit(url).path or '/'
    if urlsplit(url).query:
        target += '?' + urlsplit(url).query
    matches = []
    for _, group_rules in selected:
        for directive, pattern in group_rules:
            end = pattern.endswith('$')
            body = pattern[:-1] if end else pattern
            regex = '^' + '.*'.join(re.escape(part) for part in body.split('*')) + ('$' if end else '')
            if re.search(regex, target):
                matches.append((len(body.replace('*', '')), directive == 'allow'))
    return max(matches, default=(0, True))[1]


@dataclass
class Page:
    html: str
    url: str
    observed_at: datetime

    @property
    def soup(self):
        return BeautifulSoup(self.html, 'html.parser')


class PublicClient:
    def __init__(self, base_url: str, cache_dir: Path, delay=2.0, timeout=15, ttl=21600, transport=None, use_curl=False, cookies=None, rate_dir=None):
        self.base_url = base_url
        self.cache_dir = cache_dir
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self.delay, self.timeout, self.ttl = delay, timeout, ttl
        self.last_request = 0.0
        self.robot_text: str | None = None
        self.use_curl = use_curl
        self.rate_dir = Path(rate_dir) if rate_dir else Path('.local/rate_limits')
        self.client = httpx.AsyncClient(timeout=timeout, follow_redirects=False, transport=transport, cookies=cookies, headers={'User-Agent': USER_AGENT, 'Accept': 'text/html,text/plain;q=0.9'})

    def validate_url(self, url: str):
        # Wake Up publishes its site over plain HTTP. This explicit origin is
        # the only HTTP exception; TLS verification stays enabled elsewhere.
        try:
            parsed, origin = urlsplit(url), urlsplit(self.base_url)
            def identity(value):
                port = value.port if value.port is not None else {'http': 80, 'https': 443}.get(value.scheme)
                return value.scheme, value.hostname, port
            configured = identity(origin)
            allowed = origin.scheme == 'https' or configured == ('http', 'wakeupmafia.ru', 80)
            valid = allowed and identity(parsed) == configured and parsed.username is None and parsed.password is None and origin.username is None and origin.password is None
        except ValueError:
            valid = False
        if not valid:
            raise SourceError('policy_blocked', 'Redirect or request outside the configured permitted origin')

    async def close(self):
        await self.client.aclose()

    async def _request(self, url: str, headers=None, method='GET'):
        self.validate_url(url)
        if self.delay <= 0:
            return await self._request_unlocked(url, headers, method)
        self.rate_dir.mkdir(parents=True, exist_ok=True)
        stamp = self.rate_dir / (urlsplit(url).hostname + '.time')
        lock = FileLock(str(stamp) + '.lock', timeout=60, thread_local=False)
        try:
            await asyncio.to_thread(lock.acquire)
        except RateLockTimeout as error:
            raise SourceError('unavailable', 'Source request interval is busy; collection deferred', retry_after=60) from error
        try:
            previous = float(stamp.read_text()) if stamp.exists() else 0
            wait = self.delay - (time.time() - previous)
            if wait > 0:
                await asyncio.sleep(min(wait, self.delay))
            stamp.write_text(str(time.time()))
            return await self._request_unlocked(url, headers, method)
        finally:
            await asyncio.to_thread(lock.release)

    async def _request_unlocked(self, url: str, headers=None, method='GET'):
        self.validate_url(url)
        wait = self.delay - (time.monotonic() - self.last_request)
        if wait > 0:
            await asyncio.sleep(wait)
        self.last_request = time.monotonic()
        log.info('%s %s', method, url)
        try:
            if self.use_curl:
                # Optional native TLS transport for hosts whose Python TLS stack
                # cannot connect. Same URL, policy, robots and rate limits apply.
                with tempfile.TemporaryDirectory(dir=self.cache_dir) as temporary:
                    folder = Path(temporary)
                    command = ['curl', '--silent', '--show-error', '--max-time', str(self.timeout), '--max-filesize', '20000000', '--dump-header', str(folder / 'headers'), '--output', str(folder / 'body'), '--user-agent', USER_AGENT]
                    if method != 'GET':
                        command.extend(['--request', method])
                    request_headers = dict(headers or {})
                    cookie = self.client.build_request(method, url).headers.get('cookie')
                    if cookie:
                        request_headers['Cookie'] = cookie
                    if request_headers:
                        # Session and CSRF headers never enter process arguments.
                        if any('\r' in str(v) or '\n' in str(v) for v in request_headers.values()):
                            raise ValueError('Invalid request header')
                        private_headers = folder / 'request-headers'
                        private_headers.write_text(''.join(f'{k}: {v}\n' for k, v in request_headers.items()), encoding='utf-8')
                        private_headers.chmod(0o600)
                        command.extend(['--header', '@' + str(private_headers)])
                    process = await asyncio.create_subprocess_exec(*command, url, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
                    try:
                        _, stderr = await asyncio.wait_for(process.communicate(), self.timeout + 2)
                    except TimeoutError:
                        process.kill()
                        await process.communicate()
                        raise
                    if process.returncode:
                        raise SourceError('unavailable', f'Native public HTTP failed (curl {process.returncode})')
                    raw = (folder / 'headers').read_text(encoding='iso-8859-1').strip().split('\n\n')[-1]
                    lines = raw.splitlines()
                    status = int(lines[0].split()[1])
                    response_headers = [line.split(':', 1) for line in lines[1:] if ':' in line]
                    response = httpx.Response(status, headers=[(k.strip(), v.strip()) for k, v in response_headers], content=(folder / 'body').read_bytes(), request=httpx.Request(method, url))
                    self.client.cookies.extract_cookies(response)
            else:
                response = await asyncio.wait_for(self.client.request(method, url, headers=headers), timeout=self.timeout + 1)
        except (httpx.HTTPError, TimeoutError, OSError) as error:
            raise SourceError('unavailable', f'Public HTTP failed: {type(error).__name__}') from error
        if response.status_code in (401, 403):
            raise SourceError('auth_required', f'Access restricted (HTTP {response.status_code}); no bypass attempted')
        if response.status_code == 429:
            value = response.headers.get('retry-after', '')
            try:
                seconds = float(value) if value.isdigit() else (parsedate_to_datetime(value) - now()).total_seconds()
            except (TypeError, ValueError, OverflowError):
                seconds = 600
            raise SourceError('unavailable', 'Rate limited by source; collection paused', retry_after=max(600, seconds))
        return response

    async def get(self, path: str) -> Page:
        return await self._document(path)

    async def post_result(self, path: str, context_url: str | None = None) -> Page:
        """The observed Media Game button loads results with an empty POST."""
        url = urljoin(self.base_url, path)
        if urlsplit(url).hostname != 'mediagame.by' or not re.fullmatch(r'/xhr/game/\d+', urlsplit(url).path):
            raise SourceError('policy_blocked', 'POST is restricted to the verified read-only result route')
        if context_url:
            self.validate_url(context_url)
            if not re.fullmatch(r'/tournament/[^/]+', urlsplit(context_url).path):
                raise SourceError('policy_blocked', 'Result context must be its observed tournament page')
        return await self._document(url, method='POST', context_url=context_url)

    async def _document(self, path: str, method='GET', context_url=None, refresh=False) -> Page:
        url = urljoin(self.base_url, path)
        self.validate_url(url)
        if self.robot_text is None:
            robots = await self._request(urljoin(self.base_url, 'robots.txt'))
            if robots.status_code == 404:
                self.robot_text = ''
            elif robots.status_code == 200 and '<html' not in robots.text[:200].lower():
                self.robot_text = robots.text
            else:
                raise SourceError('robots_blocked', 'robots.txt could not be verified')
        if not robots_allowed(self.robot_text, url):
            raise SourceError('robots_blocked', 'robots.txt disallows this URL')
        cache_key = url if method == 'GET' else method + ' ' + url
        cache_path = self.cache_dir / (hashlib.sha256(cache_key.encode()).hexdigest() + '.json')
        cached = json.loads(cache_path.read_text(encoding='utf-8')) if cache_path.exists() else None
        if cached and not refresh and time.time() - cached['saved'] < self.ttl:
            return Page(cached['html'], url, datetime.fromisoformat(cached['observed_at']))
        headers = {}
        if method == 'POST':
            headers['X-Requested-With'] = 'XMLHttpRequest'
            headers['Accept'] = 'application/json'
            if context_url:
                context = await self._document(context_url, refresh=True)
                token = context.soup.select_one('meta[name="csrf-token"]')
                if token is None or not token.get('content'):
                    raise SourceError('schema_changed', 'Observed CSRF meta token missing; result request stopped')
                headers['X-CSRF-TOKEN'] = token['content']
                headers['Referer'] = context_url
        if cached and not refresh:
            headers.update({key: cached[field] for key, field in [('If-None-Match', 'etag'), ('If-Modified-Since', 'last_modified')] if cached.get(field)})
        response = await self._request(url, headers, method)
        # Follow only observed same-origin redirects, rechecking robots at each hop.
        for _ in range(5):
            if response.status_code not in (301, 302, 303, 307, 308):
                break
            redirected = urljoin(str(response.url), response.headers.get('location', ''))
            self.validate_url(redirected)
            if re.search(r'/(login|signin|identity)(/|$)', urlsplit(redirected).path, re.I):
                raise SourceError('auth_required', 'Redirect to authentication; no bypass attempted')
            if not robots_allowed(self.robot_text, redirected):
                raise SourceError('robots_blocked', 'Redirect blocked by robots.txt')
            method = 'GET' if response.status_code in (301, 302, 303) else method
            response = await self._request(redirected, method=method)
        checked_at = now()
        if response.status_code == 304 and cached:
            html = cached['html']
        elif response.status_code == 200:
            html = response.text
        else:
            raise SourceError('unavailable', f'Public document returned HTTP {response.status_code}')
        if re.search(r'please wait while your request is being verified|checking your browser|cf-chl-|captcha', html[:15000], re.I):
            raise SourceError('auth_required', 'Technical verification encountered; stopped without bypass')
        entry = {'html': html, 'saved': time.time(), 'observed_at': checked_at.isoformat(), 'etag': response.headers.get('etag'), 'last_modified': response.headers.get('last-modified')}
        temp = cache_path.with_suffix('.tmp')
        temp.write_text(json.dumps(entry), encoding='utf-8')
        temp.replace(cache_path)
        return Page(html, str(response.url), checked_at)


def number(text: str) -> float | None:
    clean = re.sub(r'[\s\u00a0%]', '', text).replace(',', '.')
    if clean in ('', '-', '—', '–'):
        return None
    return float(clean)


def next_page(soup: BeautifulSoup, current_url: str, allowed_path: str) -> str | None:
    """Follow actual numeric pagination links; never synthesize an endpoint."""
    from urllib.parse import parse_qs
    def index(url):
        parsed = urlsplit(url)
        if 'page' in parse_qs(parsed.query):
            return int(parse_qs(parsed.query)['page'][0])
        tail = parsed.path.rstrip('/').split('/')[-1]
        if re.fullmatch(r'/Players/\d+/\d+/?', parsed.path):
            return 1
        if re.fullmatch(r'/SerieOfTournament/Games/\d+/?', parsed.path):
            return 1
        return int(tail) if tail.isdigit() else 1
    current = index(current_url)
    links = []
    for link in soup.select('a[href]'):
        target = urljoin(current_url, link['href'])
        if urlsplit(target).netloc != urlsplit(current_url).netloc:
            continue
        if link.get_text(strip=True).isdigit() and urlsplit(target).path.startswith(allowed_path):
            rank = index(target)
            if rank > current:
                links.append((rank, target))
    return min(links)[1] if links else None


class Adapter(ABC):
    source: SourceId
    base_url: str

    @abstractmethod
    async def collect(self, client: PublicClient, kind: str, since: datetime, cursor: str | None, max_pages: int) -> Batch:
        """Return verified data, explicit limitations and a resumable cursor."""
