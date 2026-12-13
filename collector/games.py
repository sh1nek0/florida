"""Resumable public-results crawler; commits each page to the local SQLite DB."""
from __future__ import annotations

import argparse
import asyncio
import json
import logging
import os
import re
import time
from datetime import datetime, timedelta
from pathlib import Path
from urllib.parse import urljoin, urlsplit
from uuid import uuid4

import yaml
from filelock import FileLock, Timeout

from collector.adapters.base import PublicClient, SourceError
from collector.game_results import parse_go, parse_media, parse_mu
from collector.wakeup_results import parse_wakeup
from collector.profiles import SEEDS as PROFILE_SEEDS, is_catalogue, parse_accounts
from collector.schemas import Batch, ParseRun, now
from core.database import Database
from core.export import export, replace_file

log = logging.getLogger(__name__)
# These are observed catalogue/result links, not generated game endpoints.
SEEDS = {
    'mafiauniverse': ['https://mafiauniverse.org/SerieOfTournaments', 'https://mafiauniverse.org/SerieOfTournament/Games/238', 'https://mafiauniverse.org/SerieOfTournaments/2024/False/25/1', 'https://mafiauniverse.org/SerieOfTournaments/2025/False/25/1', 'https://mafiauniverse.org/Tournaments/2024/False/25/1', 'https://mafiauniverse.org/Tournaments/2025/False/25/1'],
    'media_game': ['https://mediagame.by/tournaments'],
    'go_mafia': ['https://gomafia.pro/tournament/2701', 'https://gomafia.pro/tournaments', 'https://gomafia.pro/tournaments?time=finished&fsm=all'],
    'wakeup_mafia': ['http://wakeupmafia.ru/api/events'],
    'polemica': [],
}


def priority(url):
    path = urlsplit(url).path
    if path.startswith('/Players') or path == '/rating' or path == '/api/getPlayersList':
        return 30
    if path.startswith('/Games/Details/'):
        return 50
    if path.startswith('/xhr/game/'):
        return 10
    if '/Games/' in path:
        return 10
    return 20


def parse_page(source, page, context=None):
    if is_catalogue(source, page.url):
        return parse_accounts(source, page)
    if source == 'mafiauniverse':
        return parse_mu(page)
    if source == 'go_mafia':
        return parse_go(page)
    if source == 'media_game':
        return parse_media(page, context)
    if source == 'wakeup_mafia':
        return parse_wakeup(page)
    return Batch(source=source, status='needs_review', observed_at=page.observed_at, coverage='public_pages_observed', limitations=['На полученной странице ещё не подтверждена структура отдельных результатов.']), []


def record_run(database, batch, started, kind='games'):
    record = ParseRun(id=str(uuid4()), source=batch.source, started_at=started, finished_at=now(), status=batch.status, kind=kind, accounts=len(batch.accounts), tournaments=len(batch.tournaments), games=len(batch.games), game_results=len(batch.game_results), limitations=batch.limitations)
    database.ingest(batch, kind, record.model_dump(mode='json'))


def queue_status(database):
    counts = {}
    for row in database.connection.execute('SELECT source,status,COUNT(*) n FROM game_crawl_queue GROUP BY source,status'):
        counts.setdefault(row['source'], {})[row['status']] = row['n']
    return counts


def heartbeat(database, path, started, processed, running=True):
    data = {'running': running, 'pid': os.getpid(), 'started_at': started.isoformat(), 'updated_at': now().isoformat(), 'pages_processed': processed, 'game_results': database.connection.execute('SELECT COUNT(*) FROM game_results').fetchone()[0], 'participant_rows': database.connection.execute("SELECT COALESCE(SUM(json_array_length(json_extract(payload,'$.participants'))),0) FROM game_results").fetchone()[0], 'queue': queue_status(database)}
    temporary = path.with_suffix('.tmp')
    temporary.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding='utf-8')
    try:
        replace_file(temporary, path)
    except OSError as exception:
        log.warning('Status file update deferred: %s', type(exception).__name__)
    return data


async def crawl(database, config, state, sources, *, transport='curl', max_pages=1000, output=None, mappings=None, watch=False):
    state.mkdir(parents=True, exist_ok=True)
    started, processed, last_export = now(), 0, 0.0
    status_path, stop_path = state / 'games-status.json', state / 'games-stop'
    clients = {}
    auth_versions = {}
    for source in sources:
        if source == 'polemica':
            record_run(database, Batch(source=source, status='policy_blocked', coverage='not_collected', limitations=['Автоматический сбор чужих данных запрещён соглашением Polemica (§2.1.2). Требуется разрешение владельца.']), now())
            continue
        if source == 'wakeup_mafia':
            with database.write():
                database.connection.execute("UPDATE game_crawl_queue SET status='policy_blocked',error='Superseded by the verified HTTP catalogue' WHERE source='wakeup_mafia' AND url IN ('https://wakeupmafia.ru/','http://wakeupmafia.ru/')")
        for url in [*SEEDS[source], *PROFILE_SEEDS.get(source, [])]:
            database.enqueue_games(source, [url], priority=0)
        clients[source] = PublicClient(config['sources'][source], state / 'http' / source, delay=config['request_delay'], timeout=config['timeout'], ttl=config['cache_ttl'], use_curl=transport == 'curl')
    with database.write():
        database.connection.execute("UPDATE game_crawl_queue SET status='pending' WHERE status='processing'")
        database.connection.execute("UPDATE game_crawl_queue SET status='superseded',error='Catalogue switched to the observed 100-row page size' WHERE source='mafiauniverse' AND status='pending' AND (url LIKE 'https://mafiauniverse.org/Players/%/25/%' OR url='https://mafiauniverse.org/Players')")
        database.connection.execute("UPDATE game_crawl_queue SET status='outside_period',error='Tournament ended before 2024-01-01' WHERE source='go_mafia' AND status='pending' AND url IN (SELECT source_url FROM tournaments WHERE source='go_mafia' AND COALESCE(json_extract(payload,'$.end_date'),json_extract(payload,'$.start_date'),'9999')<'2024-01-01')")
        database.connection.execute("UPDATE game_crawl_queue SET status='pending' WHERE status='unavailable' AND attempts<3 AND attempted_at<?", ((now() - timedelta(minutes=10)).isoformat(),))
    suspended = {}
    last_source = None
    last_catalogue = {}
    last_cycle = time.monotonic()
    try:
        while processed < max_pages or watch:
            if stop_path.exists():
                break
            # Login is manual. Load only a DPAPI session produced on this PC;
            # never copy it to the durable/public GitHub state.
            for auth_source in ('go_mafia', 'mafiauniverse'):
                session = Path('.local/auth') / auth_source / 'session.dpapi'
                if auth_source not in clients or not session.exists() or auth_versions.get(auth_source) == session.stat().st_mtime_ns:
                    continue
                from collector.auth import session_cookies
                cookies = session_cookies(session, urlsplit(config['sources'][auth_source]).hostname)
                await clients[auth_source].close()
                clients[auth_source] = PublicClient(config['sources'][auth_source], session.parent / 'cache', delay=config['request_delay'], timeout=config['timeout'], ttl=config['cache_ttl'], use_curl=transport == 'curl', cookies=cookies)
                auth_versions[auth_source] = session.stat().st_mtime_ns
                with database.write():
                    database.connection.execute("UPDATE game_crawl_queue SET status='pending' WHERE source=? AND status='auth_required'", (auth_source,))
                log.info('Loaded manually authorized local %s session', auth_source)
            pending = database.connection.execute("SELECT * FROM game_crawl_queue WHERE status='pending' ORDER BY priority,url").fetchall()
            available = [r for r in pending if r['source'] in clients and suspended.get(r['source'], 0) <= time.monotonic()]
            row = next((r for r in available if r['source'] != last_source), available[0] if available else None)
            if row is not None:
                # Interleave accounts and games for each source: neither a large
                # player catalogue nor a large game archive can starve the other.
                row = next((r for r in available if r['source'] == row['source'] and is_catalogue(r['source'], r['url']) != last_catalogue.get(row['source'], False)), row)
            if row is None:
                heartbeat(database, status_path, started, processed)
                if not watch:
                    break
                # Retry transient connection failures slowly, never auth barriers.
                with database.write():
                    retry_after = (now() - timedelta(minutes=10)).isoformat()
                    database.connection.execute("UPDATE game_crawl_queue SET status='pending' WHERE status='unavailable' AND attempts<3 AND attempted_at<?", (retry_after,))
                    if time.monotonic() - last_cycle > 21600:
                        database.connection.execute("UPDATE game_crawl_queue SET status='pending' WHERE status='done' AND priority<50")
                        last_cycle = time.monotonic()
                await asyncio.sleep(10)
                continue
            source, url = row['source'], row['url']
            last_source = source
            last_catalogue[source] = is_catalogue(source, url)
            attempt_started = now()
            with database.write():
                database.connection.execute("UPDATE game_crawl_queue SET status='processing',attempts=attempts+1,attempted_at=? WHERE url=?", (attempt_started.isoformat(), url))
            try:
                page = await clients[source].post_result(url, context_url=row['discovered_from']) if source == 'media_game' and re.fullmatch(r'/xhr/game/\d+', urlsplit(url).path) else await clients[source].get(url)
                context = await clients[source].get(row['discovered_from']) if source == 'media_game' and urlsplit(url).path.startswith('/xhr/game/') else None
                batch, links = parse_page(source, page, context)
                if source == 'mafiauniverse' and source in auth_versions:
                    for collection in (batch.accounts, batch.tournaments, batch.game_results):
                        for item in collection:
                            item.visibility = 'authenticated'
                for target in links:
                    database.enqueue_games(source, [target], discovered_from=url, priority=priority(target))
                status, error = 'done', None
            except SourceError as exception:
                status, error = exception.status, str(exception)
                batch = Batch(source=source, status=status, coverage='not_collected', limitations=[error])
                if status in ('unavailable', 'robots_blocked'):
                    suspended[source] = time.monotonic() + max(600, exception.retry_after or 0)
            except Exception as exception:
                status, error = 'schema_changed', f'Parser validation failed: {type(exception).__name__}'
                batch = Batch(source=source, status=status, coverage='not_collected', limitations=[error])
                log.exception('Result parser failed for %s', url)
            record_run(database, batch, attempt_started, 'profiles' if is_catalogue(source, url) else 'games')
            with database.write():
                database.connection.execute('UPDATE game_crawl_queue SET status=?,error=? WHERE url=?', (status, error, url))
            processed += 1
            summary = heartbeat(database, status_path, started, processed)
            log.info('%s %s: %s; results=%s total=%s', source, urlsplit(url).path, status, len(batch.game_results), summary['game_results'])
            if output and ((batch.game_results or batch.accounts or batch.result_event_snapshot) and (time.monotonic() - last_export >= 60 or batch.result_event_snapshot and not batch.game_results)):
                try:
                    export(database, output, mappings, include_authenticated=True)
                except (OSError, Timeout) as exception:
                    # A preview file lock must never stop durable collection.
                    log.warning('Preview export deferred: %s; database collection continues', type(exception).__name__)
                last_export = time.monotonic()
            if not watch and processed >= max_pages:
                break
        if output:
            export(database, output, mappings, include_authenticated=True)
    finally:
        for client in clients.values():
            await client.close()
        heartbeat(database, status_path, started, processed, running=False)
    return processed


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', choices=['all', *SEEDS], default='all')
    parser.add_argument('--db', type=Path, default=Path('.local/florida.sqlite'))
    parser.add_argument('--state', type=Path, default=Path('.local/state'))
    parser.add_argument('--config', type=Path, default=Path('collector/config.yaml'))
    parser.add_argument('--output', type=Path, default=Path('web/public/data'))
    parser.add_argument('--mappings', type=Path, default=Path('data/mappings'))
    parser.add_argument('--transport', choices=['curl', 'httpx'], default='curl')
    parser.add_argument('--max-pages', type=int, default=1000)
    parser.add_argument('--watch', action='store_true', help='Stay in background; refresh catalogues every six hours')
    args = parser.parse_args()
    if args.max_pages < 1:
        parser.error('--max-pages must be positive')
    args.state.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(level=logging.INFO, format='%(asctime)s %(levelname)s %(message)s')
    with FileLock(str(args.state / 'games-worker.lock'), timeout=0):
        stop = args.state / 'games-stop'
        if stop.exists():
            stop.unlink()
        database = Database(args.db)
        try:
            config = yaml.safe_load(args.config.read_text(encoding='utf-8'))
            asyncio.run(crawl(database, config, args.state, list(SEEDS) if args.source == 'all' else [args.source], transport=args.transport, max_pages=args.max_pages, output=args.output, mappings=args.mappings, watch=args.watch))
        finally:
            database.close()


if __name__ == '__main__':
    main()
