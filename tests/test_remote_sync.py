from pathlib import Path
from types import SimpleNamespace

from collector.schemas import Batch, PlayerAccount, SourceGameResult
from collector.sync_remote import sync
from core.database import Database


def test_remote_public_results_merge_preserves_local_authenticated_data(tmp_path, monkeypatch):
    repository = tmp_path / 'remote'
    remote = Database(repository / 'florida.sqlite')
    try:
        remote.ingest(Batch(source='media_game', game_results=[SourceGameResult(source='media_game', external_id='1', source_url='https://mediagame.by/tournament/test?game=1')]), 'games', {'id': 'remote'})
    finally:
        remote.close()
    target = Database(tmp_path / 'local.sqlite')
    try:
        target.ingest(Batch(source='go_mafia', accounts=[PlayerAccount(source='go_mafia', external_id='2', nickname='Test A', source_url='https://gomafia.pro/stats/2', visibility='authenticated')]), 'games', {'id': 'local'})
        monkeypatch.setattr('collector.sync_remote.subprocess.run', lambda *args, **kwargs: SimpleNamespace(stdout='test-revision'))
        state = tmp_path / 'state'
        state.mkdir()
        sync(repository, target, state, tmp_path / 'view', tmp_path / 'maps')
        assert len(target.records('game_results')) == 1
        assert target.records('accounts')[0].visibility == 'authenticated'
        runs = target.connection.execute('SELECT COUNT(*) FROM parse_runs').fetchone()[0]
        sync(repository, target, state, tmp_path / 'view', tmp_path / 'maps')
        assert target.connection.execute('SELECT COUNT(*) FROM parse_runs').fetchone()[0] == runs
    finally:
        target.close()
