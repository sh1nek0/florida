"""Merge public Media Game results from the existing private collector state."""
from __future__ import annotations

import argparse
import json
import logging
import os
import sqlite3
import subprocess
import time
from pathlib import Path
from uuid import uuid4

from filelock import FileLock

from collector.schemas import Batch, PlayerAccount, SourceGameResult, Tournament, now
from core.database import Database
from core.export import export

log = logging.getLogger(__name__)


def sync(repository, database, state, output, mappings):
    environment = {**os.environ, 'GIT_TERMINAL_PROMPT': '0', 'GCM_INTERACTIVE': 'Never'}
    subprocess.run(['git', '-C', str(repository), 'pull', '--ff-only'], capture_output=True, check=True, timeout=60, env=environment)
    revision = subprocess.run(['git', '-C', str(repository), 'rev-parse', 'HEAD'], capture_output=True, text=True, check=True, timeout=10).stdout.strip()
    marker = state / 'media-sync-revision'
    if marker.exists() and marker.read_text(encoding='utf-8') == revision:
        return
    connection = sqlite3.connect((repository / 'florida.sqlite').resolve().as_uri() + '?mode=ro', uri=True)
    try:
        def records(table, model):
            return [record for row in connection.execute(f"SELECT payload FROM {table} WHERE source='media_game'") if (record := model.model_validate_json(row[0])).visibility == 'public']
        batch = Batch(source='media_game', accounts=records('accounts', PlayerAccount), tournaments=records('tournaments', Tournament), game_results=records('game_results', SourceGameResult), coverage='public_game_results_partial', limitations=['Media Game загружается серверным сборщиком; локальная база получает его публичные результаты.'])
    finally:
        connection.close()
    database.ingest(batch, 'games', {'id': str(uuid4()), 'source': 'media_game', 'kind': 'remote_public_sync', 'finished_at': now().isoformat(), 'game_results': len(batch.game_results)})
    export(database, output, mappings, include_authenticated=True)
    marker.write_text(revision, encoding='utf-8')
    (state / 'media-sync-status.json').write_text(json.dumps({'pid': os.getpid(), 'updated_at': now().isoformat(), 'revision': revision, 'game_results': len(batch.game_results)}), encoding='utf-8')
    log.info('Merged %s public Media Game results into local SQLite', len(batch.game_results))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--repository', type=Path, default=Path('.private-state'))
    parser.add_argument('--db', type=Path, default=Path('.local/florida.sqlite'))
    parser.add_argument('--state', type=Path, default=Path('.local/state'))
    parser.add_argument('--output', type=Path, default=Path('web/public/data'))
    parser.add_argument('--mappings', type=Path, default=Path('data/mappings'))
    parser.add_argument('--watch', action='store_true')
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format='%(asctime)s %(levelname)s %(message)s')
    args.state.mkdir(parents=True, exist_ok=True)
    with FileLock(str(args.state / 'media-sync.lock'), timeout=0):
        stop = args.state / 'media-sync-stop'
        if stop.exists():
            stop.unlink()
        database = Database(args.db)
        try:
            while True:
                try:
                    sync(args.repository, database, args.state, args.output, args.mappings)
                    from collector.remote_backfill import advance
                    advance(args.repository, args.state)
                except Exception as error:
                    log.warning('Public state sync deferred: %s', type(error).__name__)
                    if not args.watch:
                        raise
                if not args.watch:
                    break
                for _ in range(30):
                    if stop.exists():
                        return
                    time.sleep(10)
        finally:
            database.close()


if __name__ == '__main__':
    main()
