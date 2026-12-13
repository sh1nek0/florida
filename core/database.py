from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from pathlib import Path

from filelock import FileLock

from collector.schemas import Batch, Game, PlayerAccount, RatingSnapshot, Tournament, stable_id

ENTITY_TYPES = {'accounts': PlayerAccount, 'tournaments': Tournament, 'games': Game, 'ratings': RatingSnapshot}


class Database:
    def __init__(self, path: Path):
        path.parent.mkdir(parents=True, exist_ok=True)
        self.path = path
        self.lock = FileLock(str(path) + '.lock', timeout=60)
        self.connection = sqlite3.connect(path, timeout=60)
        self.connection.row_factory = sqlite3.Row
        self.connection.execute('PRAGMA foreign_keys=ON')
        self.connection.execute('PRAGMA journal_mode=WAL')
        with self.write():
            for table in ENTITY_TYPES:
                self.connection.execute(f'''CREATE TABLE IF NOT EXISTS {table} (
                    id TEXT PRIMARY KEY, source TEXT NOT NULL, external_id TEXT NOT NULL,
                    source_url TEXT NOT NULL, payload TEXT NOT NULL, UNIQUE(source,external_id))''')
            self.connection.executescript('''
                CREATE TABLE IF NOT EXISTS source_states (key TEXT PRIMARY KEY, payload TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS parse_runs (id TEXT PRIMARY KEY, source TEXT NOT NULL, payload TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS identity_matches (id TEXT PRIMARY KEY, payload TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS derived_games (id TEXT PRIMARY KEY, payload TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS player_statistics (id TEXT PRIMARY KEY, payload TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS fgr_snapshots (id TEXT PRIMARY KEY, payload TEXT NOT NULL);
                PRAGMA user_version=1;
            ''')

    @contextmanager
    def write(self):
        with self.lock:
            with self.connection:
                yield

    def close(self):
        self.connection.close()

    def records(self, table):
        if table not in ENTITY_TYPES:
            raise ValueError('Unknown entity table')
        return [ENTITY_TYPES[table].model_validate_json(row['payload']) for row in self.connection.execute(f'SELECT payload FROM {table} ORDER BY id')]

    def state(self, key):
        row = self.connection.execute('SELECT payload FROM source_states WHERE key=?', (key,)).fetchone()
        return json.loads(row['payload']) if row else {}

    def ingest(self, batch: Batch, kind: str, run: dict):
        with self.write():
            for table in ENTITY_TYPES:
                records = getattr(batch, table)
                for record in records:
                    if table == 'accounts':
                        previous = self.connection.execute('SELECT payload FROM accounts WHERE source=? AND external_id=?', (record.source, record.external_id)).fetchone()
                        if previous:
                            old = PlayerAccount.model_validate_json(previous['payload'])
                            record = record.model_copy(update={'aliases': sorted(set([*record.aliases, *old.aliases, old.nickname]) - {record.nickname})})
                    self.connection.execute(f'INSERT INTO {table} VALUES (?,?,?,?,?) ON CONFLICT(source,external_id) DO UPDATE SET source_url=excluded.source_url,payload=excluded.payload', (stable_id(table, record.key), record.source, record.external_id, str(record.source_url), record.model_dump_json()))
            # Errors preserve the previous cursor so a failed page can be retried.
            key = f'{batch.source}:{kind}'
            state = self.state(key)
            if batch.status in ('partial', 'ok'):
                state['next_url'] = batch.next_url
                state['last_success'] = batch.observed_at.isoformat()
            state.update({'source': batch.source, 'kind': kind, 'status': batch.status, 'checked_at': batch.observed_at.isoformat(), 'coverage': batch.coverage, 'limitations': batch.limitations})
            self.connection.execute('INSERT OR REPLACE INTO source_states VALUES (?,?)', (key, json.dumps(state, ensure_ascii=False)))
            self.connection.execute('INSERT INTO parse_runs VALUES (?,?,?)', (run['id'], batch.source, json.dumps(run, ensure_ascii=False)))

    def persist_derived(self, games, statistics, snapshots, matches):
        collections = {
            'derived_games': [(g.id, g.to_dict()) for g in games],
            'player_statistics': [(key, value) for key, value in statistics.items()],
            'fgr_snapshots': [(item['id'], item) for item in snapshots],
            'identity_matches': [(stable_id('match', f'{item.left}:{item.right}'), item.model_dump()) for item in matches],
        }
        with self.write():
            for table, records in collections.items():
                self.connection.execute(f'DELETE FROM {table}')
                self.connection.executemany(f'INSERT INTO {table} VALUES (?,?)', [(key, json.dumps(payload, ensure_ascii=False)) for key, payload in records])
