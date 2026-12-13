from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from pathlib import Path

from filelock import FileLock

from collector.schemas import Batch, Game, PlayerAccount, RatingSnapshot, SourceGameResult, Tournament, stable_id

ENTITY_TYPES = {'accounts': PlayerAccount, 'tournaments': Tournament, 'games': Game, 'ratings': RatingSnapshot, 'game_results': SourceGameResult}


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
                unique = ', UNIQUE(source,external_id)' if table != 'game_results' else ''
                self.connection.execute(f'''CREATE TABLE IF NOT EXISTS {table} (
                    id TEXT PRIMARY KEY, source TEXT NOT NULL, external_id TEXT,
                    source_url TEXT NOT NULL, payload TEXT NOT NULL{unique})''')
            if self.connection.execute('PRAGMA user_version').fetchone()[0] == 2:
                # Results may have event-scoped original IDs. Preserve the real
                # ID while using a scoped internal key, not a fabricated ID.
                rows = self.connection.execute('SELECT payload FROM game_results').fetchall()
                self.connection.execute('DROP TABLE game_results')
                self.connection.execute('CREATE TABLE game_results (id TEXT PRIMARY KEY, source TEXT NOT NULL, external_id TEXT, source_url TEXT NOT NULL, payload TEXT NOT NULL)')
                for row in rows:
                    value = json.loads(row['payload'])
                    if value['source'] == 'go_mafia':
                        value['scope'] = f"tournament:{value['tournament_external_id']}:round:{value['number']}"
                        value['visibility'] = 'authenticated'
                    record = SourceGameResult.model_validate(value)
                    self.connection.execute('INSERT INTO game_results VALUES (?,?,?,?,?)', (stable_id('game_results', record.key), record.source, record.external_id, str(record.source_url), record.model_dump_json()))
                # Version 2 briefly imported authenticated Go data without a
                # visibility marker. Treat that legacy local data conservatively.
                for table in ('accounts', 'tournaments'):
                    for row in self.connection.execute(f"SELECT id,payload FROM {table} WHERE source='go_mafia'").fetchall():
                        payload = json.loads(row['payload'])
                        payload['visibility'] = 'authenticated'
                        self.connection.execute(f'UPDATE {table} SET payload=? WHERE id=?', (json.dumps(payload, ensure_ascii=False), row['id']))
            self.connection.executescript('''
                CREATE TABLE IF NOT EXISTS source_states (key TEXT PRIMARY KEY, payload TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS parse_runs (id TEXT PRIMARY KEY, source TEXT NOT NULL, payload TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS identity_matches (id TEXT PRIMARY KEY, payload TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS derived_games (id TEXT PRIMARY KEY, payload TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS player_statistics (id TEXT PRIMARY KEY, payload TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS fgr_snapshots (id TEXT PRIMARY KEY, payload TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS game_crawl_queue (
                    url TEXT PRIMARY KEY, source TEXT NOT NULL, discovered_from TEXT,
                    status TEXT NOT NULL DEFAULT 'pending', attempts INTEGER NOT NULL DEFAULT 0,
                    attempted_at TEXT, error TEXT, priority INTEGER NOT NULL DEFAULT 50);
                PRAGMA user_version=3;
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
            if batch.result_event_snapshot is not None:
                # Wake Up's event response is a complete replacement snapshot.
                # Retract old results when an organizer hides/unpublishes them,
                # and avoid merging corrected rows with their former contents.
                if batch.source != 'wakeup_mafia' or kind != 'games' or any(r.tournament_external_id != batch.result_event_snapshot for r in batch.game_results):
                    raise ValueError('Unsupported or inconsistent event result snapshot')
                self.connection.execute("DELETE FROM game_results WHERE source=? AND json_extract(payload,'$.tournament_external_id')=?", (batch.source, batch.result_event_snapshot))
            for table in ENTITY_TYPES:
                records = getattr(batch, table)
                for record in records:
                    if table == 'accounts':
                        previous = self.connection.execute('SELECT payload FROM accounts WHERE source=? AND external_id=?', (record.source, record.external_id)).fetchone()
                        if previous:
                            old = PlayerAccount.model_validate_json(previous['payload'])
                            statistics = {**old.statistics.model_dump(), **{k: v for k, v in record.statistics.model_dump().items() if v is not None}}
                            record = PlayerAccount.model_validate({**record.model_dump(), 'visibility': 'public' if 'public' in (record.visibility, old.visibility) else 'authenticated', 'club': record.club or old.club, 'location': record.location or old.location, 'statistics': statistics, 'aliases': sorted(set([*record.aliases, *old.aliases, old.nickname]) - {record.nickname})})
                    if table == 'game_results':
                        previous = self.connection.execute('SELECT payload FROM game_results WHERE id=?', (stable_id(table, record.key),)).fetchone()
                        if previous:
                            record = merge_result(SourceGameResult.model_validate_json(previous['payload']), record)
                    self.connection.execute(f'INSERT INTO {table} VALUES (?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET source_url=excluded.source_url,payload=excluded.payload', (stable_id(table, record.key), record.source, record.external_id, str(record.source_url), record.model_dump_json()))
            # Errors preserve the previous cursor so a failed page can be retried.
            key = f'{batch.source}:{kind}'
            state = self.state(key)
            if batch.status in ('partial', 'ok'):
                state['next_url'] = batch.next_url
                state['last_success'] = batch.observed_at.isoformat()
            state.update({'source': batch.source, 'kind': kind, 'status': batch.status, 'checked_at': batch.observed_at.isoformat(), 'coverage': batch.coverage, 'limitations': batch.limitations})
            self.connection.execute('INSERT OR REPLACE INTO source_states VALUES (?,?)', (key, json.dumps(state, ensure_ascii=False)))
            self.connection.execute('INSERT INTO parse_runs VALUES (?,?,?)', (run['id'], batch.source, json.dumps(run, ensure_ascii=False)))

    def enqueue_games(self, source, urls, discovered_from=None, priority=50):
        with self.write():
            self.connection.executemany('INSERT OR IGNORE INTO game_crawl_queue (url,source,discovered_from,priority) VALUES (?,?,?,?)', [(url, source, discovered_from, priority) for url in urls])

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


def merge_result(old: SourceGameResult, new: SourceGameResult):
    """A sparse catalogue refresh must not erase richer detail-page evidence."""
    payload = old.model_dump()
    old_has_detail = any(str(e.source_url) == str(old.source_url) for e in old.evidence)
    new_has_detail = any(str(e.source_url) == str(new.source_url) for e in new.evidence)
    for key, value in new.model_dump().items():
        if old_has_detail and not new_has_detail and key in ('played_at_text', 'played_date', 'tournament_name', 'judge') and payload.get(key) is not None:
            continue
        if key not in ('participants', 'evidence', 'limitations') and value is not None and value != 'unknown':
            payload[key] = value
    def row_key(p, index):
        return ('seat', p.seat) if p.seat is not None else ('row', index, p.external_id, p.nickname)
    rows = {row_key(p, i): p.model_dump() for i, p in enumerate(old.participants)}
    if new.participants and all(p.seat is None for p in new.participants):
        # A standings table can reorder its rows after a score correction.
        # Without source account IDs/seats it is a replacement snapshot, not
        # evidence that a row at its former position is another participant.
        rows = {}
    for index, participant in enumerate(new.participants):
        row = participant.model_dump()
        key = row_key(participant, index)
        previous = rows.get(key)
        if previous and previous.get('nickname') == row.get('nickname'):
            row = {**previous, **{k: v for k, v in row.items() if v is not None}}
        rows[key] = row
    payload['participants'] = list(rows.values())
    evidence = {str(e.source_url): e.model_dump() for e in [*old.evidence, *new.evidence]}
    payload['evidence'] = list(evidence.values())
    payload['limitations'] = sorted(set([*old.limitations, *new.limitations]))
    return SourceGameResult.model_validate(payload)
