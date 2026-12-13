"""Inspect only public landing pages and robots; raw responses stay gitignored."""
import asyncio
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urljoin

import httpx
from bs4 import BeautifulSoup

SOURCES = {
    'mafiauniverse': 'https://mafiauniverse.org/',
    'media_game': 'https://mediagame.by/',
    'go_mafia': 'https://gomafia.pro/',
    'wakeup_mafia': 'https://wakeupmafia.ru/',
    'polemica': 'https://polemicagame.com/',
}
sys.stdout.reconfigure(encoding='utf-8')


async def inspect(key, base):
    folder = Path('.local/research') / key
    folder.mkdir(parents=True, exist_ok=True)
    report = {'source': key, 'base_url': base, 'checked_at': datetime.now(timezone.utc).isoformat()}
    async with httpx.AsyncClient(timeout=30, follow_redirects=True, headers={'User-Agent': 'FloridaResearch/0.1 (public-source evaluation)'}) as client:
        for label, url in [('robots', urljoin(base, 'robots.txt')), ('home', base)]:
            try:
                response = await asyncio.wait_for(client.get(url), timeout=35)
                report[label] = {'status': response.status_code, 'url': str(response.url), 'type': response.headers.get('content-type'), 'bytes': len(response.content)}
                (folder / f'{label}.txt').write_text(response.text, encoding='utf-8')
                if label == 'robots':
                    report[label]['text'] = response.text[:6000]
                elif response.is_success:
                    soup = BeautifulSoup(response.text, 'html.parser')
                    report['links'] = list(dict.fromkeys((a.get_text(' ', strip=True)[:80], urljoin(str(response.url), a['href'])) for a in soup.select('a[href]') if not a['href'].startswith(('#', 'javascript:', 'mailto:', 'tel:'))))[:100]
                    report['scripts'] = [urljoin(str(response.url), s['src']) for s in soup.select('script[src]')][:30]
                    report['text'] = soup.get_text(' ', strip=True)[:1000]
            except (httpx.HTTPError, TimeoutError) as error:
                report[label] = {'error': type(error).__name__, 'message': str(error)}
    (folder / 'report.json').write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps(report, ensure_ascii=False), flush=True)


async def main():
    await asyncio.gather(*(inspect(key, base) for key, base in SOURCES.items()))


if __name__ == '__main__':
    asyncio.run(main())
