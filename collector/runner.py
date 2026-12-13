from __future__ import annotations

import argparse
import asyncio
import json
import logging
from datetime import datetime, timedelta, timezone
from pathlib import Path
from uuid import uuid4

import yaml
from filelock import FileLock

from collector.adapters.base import PublicClient, SourceError
from collector.adapters.go_mafia import GoMafiaAdapter
from collector.adapters.mafiauniverse import MafiaUniverseAdapter
from collector.adapters.media_game import MediaGameAdapter
from collector.adapters.polemica import PolemicaAdapter
from collector.adapters.wakeup_mafia import WakeupMafiaAdapter
from collector.schemas import Batch, ParseRun, now
from core.database import Database
from core.export import export

ADAPTERS = {adapter.source.value: adapter for adapter in (MafiaUniverseAdapter, MediaGameAdapter, GoMafiaAdapter, WakeupMafiaAdapter, PolemicaAdapter)}


async def run(args):
    config = yaml.safe_load(args.config.read_text(encoding='utf-8'))
    database = Database(args.db)
    since = datetime.fromisoformat(args.since.replace('Z', '+00:00')) if args.since else now() - timedelta(days=365)
    if since.tzinfo is None:
        since = since.replace(tzinfo=timezone.utc)
    kinds = ['ratings', 'tournaments', 'games'] if args.kind == 'all' else ['ratings', 'games'] if args.kind == 'recent' else [args.kind]
    selected = list(ADAPTERS) if args.source == 'all' else [args.source]
    results = []
    try:
        # Serialize ordinary runs without holding SQLite's writer lock over HTTP.
        with FileLock(str(args.db) + '.pipeline.lock', timeout=60):
            for source in selected:
                adapter = ADAPTERS[source]()
                if config['sources'][source] != adapter.base_url:
                    raise ValueError('Source URL differs from researched allowlist')
                client = PublicClient(adapter.base_url, args.state / 'http' / source, delay=config['request_delay'], timeout=config['timeout'], ttl=0 if args.refresh else config['cache_ttl'], use_curl=args.transport == 'curl')
                try:
                    source_failure = None
                    for kind in kinds:
                        if kind == 'games':
                            from collector.games import crawl
                            await crawl(database, config, args.state, [source], transport=args.transport, max_pages=args.max_pages or config['max_pages'])
                            continue
                        started_at = now()
                        cursor = None if args.restart else database.state(f'{source}:{kind}').get('next_url')
                        try:
                            if source_failure:
                                raise source_failure
                            batch = await adapter.collect(client, kind, since, cursor, args.max_pages or config['max_pages'])
                        except SourceError as error:
                            source_failure = error
                            batch = Batch(source=source, status=error.status, coverage='not_collected', limitations=[str(error)])
                        except Exception as error:
                            # Do not log raw response contents or personal records.
                            logging.error('%s %s failed: %s', source, kind, type(error).__name__)
                            batch = Batch(source=source, status='schema_changed', coverage='not_collected', limitations=[f'Validation/parser failure: {type(error).__name__}; review required.'])
                        record = ParseRun(id=str(uuid4()), source=source, started_at=started_at, finished_at=now(), status=batch.status, kind=kind, accounts=len(batch.accounts), tournaments=len(batch.tournaments), games=len(batch.games), limitations=batch.limitations)
                        database.ingest(batch, kind, record.model_dump(mode='json'))
                        results.append(record.model_dump(mode='json'))
                        print(json.dumps({'source': source, 'kind': kind, 'status': batch.status, 'accounts': len(batch.accounts), 'tournaments': len(batch.tournaments), 'games': len(batch.games)}, ensure_ascii=True), flush=True)
                finally:
                    await client.close()
            export(database, args.output, args.mappings)
    finally:
        database.close()
    return results


def main():
    parser = argparse.ArgumentParser(description='Collect only researched public data from the five MVP sources')
    parser.add_argument('--source', choices=['all', *ADAPTERS], default='all')
    parser.add_argument('--kind', choices=['all', 'recent', 'games', 'ratings', 'tournaments', 'profiles'], default='all')
    parser.add_argument('--since', help='ISO datetime; default last 365 days. Does not imply complete historical coverage.')
    parser.add_argument('--max-pages', type=int)
    parser.add_argument('--restart', action='store_true', help='Start at the first public catalogue page')
    parser.add_argument('--refresh', action='store_true', help='Revalidate HTTP cache')
    parser.add_argument('--transport', choices=['httpx', 'curl'], default='httpx', help='Optional native TLS transport; identical public URLs and policy checks')
    parser.add_argument('--config', type=Path, default=Path('collector/config.yaml'))
    parser.add_argument('--db', type=Path, default=Path('.local/florida.sqlite'))
    parser.add_argument('--state', type=Path, default=Path('.local/state'))
    parser.add_argument('--mappings', type=Path, default=Path('data/mappings'))
    parser.add_argument('--output', type=Path, default=Path('web/public/data'))
    args = parser.parse_args()
    if args.max_pages is not None and args.max_pages < 1:
        parser.error('--max-pages must be positive')
    logging.basicConfig(level=logging.INFO, format='%(asctime)s %(levelname)s %(message)s')
    asyncio.run(run(args))


if __name__ == '__main__':
    main()
