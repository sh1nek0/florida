import json
from datetime import date

import pytest

from collector.schemas import Batch, PlayerAccount, ResultParticipant, SourceGameResult, Tournament
from core.database import Database
from core.export import export
from core.identity_editor import IdentityEditor
from core.period import result_period
from core.identity import result_row_id


def setup(tmp_path):
    db = Database(tmp_path / 'db.sqlite')
    accounts = [PlayerAccount(source=source, external_id=str(i), source_url=url, nickname=f'Test {i}') for i, (source, url) in enumerate([('mafiauniverse', 'https://mafiauniverse.org/Player/0'), ('media_game', 'https://mediagame.by/player/1'), ('go_mafia', 'https://gomafia.pro/stats/2'), ('wakeup_mafia', 'http://wakeupmafia.ru/profile/user_3')])]
    for i, account in enumerate(accounts):
        db.ingest(Batch(source=account.source, accounts=[account]), 'profiles', {'id': str(i)})
    base = tmp_path / 'base' / 'identity.json'
    base.parent.mkdir()
    base.write_text('{}', encoding='utf-8')
    return db, accounts, IdentityEditor(db, tmp_path / 'private' / 'identity.json', base)


def test_merge_expands_existing_groups_preserves_name_and_survives_reload(tmp_path):
    db, accounts, editor = setup(tmp_path)
    try:
        ids = [editor.resolver().player_id(a.key) for a in accounts]
        editor.mutate('merge', ids[0], [a.key for a in accounts[:2]], 'RF')
        editor.mutate('merge', ids[2], [a.key for a in accounts[2:]], 'Other')
        # Selecting one account from each existing group joins both entire groups.
        editor.mutate('merge', ids[0], [accounts[0].key, accounts[2].key], 'RF')
        loaded = IdentityEditor(db, editor.path, editor.base).resolver()
        assert {loaded.player_id(a.key) for a in accounts} == {ids[0]}
        assert loaded.display_name(ids[0], 'fallback') == 'RF'
        assert loaded.rules['redirects'][ids[2]] == ids[0]
        editor.mutate('unlink', ids[0], [accounts[0].key])
        loaded = editor.resolver()
        assert loaded.player_id(accounts[0].key) != ids[0]
        assert {loaded.player_id(a.key) for a in accounts[1:]} == {ids[0]}
    finally:
        db.close()


def test_unknown_or_forbidden_merge_does_not_change_file_and_separate_editors_keep_updates(tmp_path):
    db, accounts, editor = setup(tmp_path)
    try:
        ids = [editor.resolver().player_id(a.key) for a in accounts]
        editor.mutate('merge', ids[0], [accounts[0].key], 'First')
        before = editor.path.read_bytes()
        with pytest.raises(ValueError):
            editor.mutate('merge', ids[0], ['mafiauniverse:not-known'], 'Wrong')
        assert editor.path.read_bytes() == before
        other = IdentityEditor(db, editor.path, editor.base)
        other.mutate('merge', ids[2], [accounts[2].key], 'Second')
        assert editor.resolver().rules['names'] == {ids[0]: 'First', ids[2]: 'Second'}
        editor.base.write_text(json.dumps({'never_merge': [[accounts[0].key, accounts[1].key]]}), encoding='utf-8')
        before = editor.path.read_bytes()
        with pytest.raises(ValueError):
            editor.mutate('merge', ids[0], [accounts[1].key], 'Wrong')
        assert editor.path.read_bytes() == before
    finally:
        db.close()


def test_unified_profile_contains_both_sources_games_and_profile_without_games_remains(tmp_path):
    db, accounts, editor = setup(tmp_path)
    try:
        player_id = editor.resolver().player_id(accounts[0].key)
        for i, account in enumerate(accounts[:2]):
            result = SourceGameResult(source=account.source, external_id=f'g{i}', source_url=account.source_url, played_date=date(2024, 1, 1), winner='red', participants=[ResultParticipant(seat=1, account_key=account.key, nickname=account.nickname, role='citizen', score=0)])
            db.ingest(Batch(source=account.source, game_results=[result]), 'games', {'id': f'g{i}'})
        editor.mutate('merge', player_id, [accounts[1].key], 'RF')
        manifest = export(db, tmp_path / 'output', editor.base.parent, include_authenticated=True, identity_overlay=editor.path)
        profile = json.loads((tmp_path / 'output' / 'players' / f'{player_id}.json').read_text(encoding='utf-8'))
        assert profile['nickname'] == 'RF' and len(profile['accounts']) == 2
        assert len(profile['game_results']) == 2 and profile['activity']['dated_records'] == 2
        other_id = editor.resolver().player_id(accounts[3].key)
        other = json.loads((tmp_path / 'output' / 'players' / f'{other_id}.json').read_text(encoding='utf-8'))
        assert other['activity']['status'] == 'profile_only' and other['accounts'][0]['source_url'] == str(accounts[3].source_url)
        assert manifest['summary']['players'] == 3
        # Local curation must not silently enter the public export.
        public = export(db, tmp_path / 'public', editor.base.parent)
        assert public['summary']['players'] == 4
    finally:
        db.close()


def test_requested_period_does_not_turn_event_or_creation_time_into_game_date():
    result = SourceGameResult(source='go_mafia', external_id='1', source_url='https://gomafia.pro/tournament/1', tournament_external_id='1')
    old = Tournament(source='go_mafia', external_id='1', source_url=result.source_url, name='Old', start_date=date(2023, 12, 31))
    current = old.model_copy(update={'start_date': date(2024, 1, 1)})
    assert result_period(result, {}) == 'undated'
    assert result_period(result, {('go_mafia', '1'): old}) == 'outside'
    assert result_period(result, {('go_mafia', '1'): current}) == 'event'
    assert result.played_date is None
    assert result_period(result.model_copy(update={'played_date': date(2023, 12, 31)}), {}) == 'outside'


def test_manual_row_binding_is_explicit_scoped_and_follows_later_group_merge(tmp_path):
    db, accounts, editor = setup(tmp_path)
    try:
        target = editor.resolver().player_id(accounts[0].key)
        other = editor.resolver().player_id(accounts[2].key)
        result = SourceGameResult(source='media_game', external_id='g', source_url='https://mediagame.by/tournament/test?game=g', played_date=date(2024, 1, 1), participants=[ResultParticipant(seat=1, nickname='RF', score=0), ResultParticipant(seat=2, nickname='RF', score=1)])
        db.ingest(Batch(source='media_game', game_results=[result]), 'games', {'id': 'manual'})
        assert len(editor.unlinked_rows('RF')) == 2
        row_id = result_row_id(result, result.participants[0], 0)
        editor.mutate('bind_rows', target, [row_id])
        assert len(editor.unlinked_rows('RF')) == 1
        editor.mutate('merge', other, [accounts[0].key], 'One RF')
        assert editor.resolver().rules['result_rows'][row_id] == other
        export(db, tmp_path / 'output', editor.base.parent, include_authenticated=True, identity_overlay=editor.path)
        profile = json.loads((tmp_path / 'output' / 'players' / f'{other}.json').read_text(encoding='utf-8'))
        assert len(profile['game_results']) == 1 and len(profile['game_results'][0]['participants']) == 1
        assert profile['game_results'][0]['participants'][0]['score'] == 0
        editor.mutate('clear_rows', other, [])
        assert len(editor.unlinked_rows('RF')) == 2
    finally:
        db.close()


def test_manual_profile_url_binds_only_exact_future_account_and_rejects_stale_preview(tmp_path):
    db, accounts, editor = setup(tmp_path)
    try:
        target = editor.resolver().player_id(accounts[0].key)
        preview = editor.preview(target, [accounts[0].key])
        editor.mutate('manual_link', target, ['https://mediagame.by/player/future-rf'], 'RF')
        with pytest.raises(ValueError, match='другой вкладке'):
            editor.mutate('merge', target, [accounts[1].key], 'RF', expected_revision=preview['revision'])
        future = PlayerAccount(source='media_game', external_id='future-rf', source_url='https://mediagame.by/player/future-rf', nickname='Different name')
        db.ingest(Batch(source='media_game', accounts=[future]), 'profiles', {'id': 'future'})
        assert editor.resolver().player_id(future.key) == target
        assert editor.resolver().player_id(accounts[1].key) != target
        before = editor.path.read_bytes()
        for invalid in ('https://evil.invalid/profile/42', 'javascript:alert(1)', 'http://gomafia.pro/stats/42', 'https://user:pass@gomafia.pro/stats/42'):
            with pytest.raises(ValueError):
                editor.mutate('manual_link', target, [invalid])
        assert editor.path.read_bytes() == before
    finally:
        db.close()


def test_future_url_binding_respects_an_explicit_never_merge_rule(tmp_path):
    db, accounts, editor = setup(tmp_path)
    try:
        target = editor.resolver().player_id(accounts[0].key)
        editor.base.write_text(json.dumps({'never_merge': [[accounts[0].key, 'media_game:future']]}), encoding='utf-8')
        editor.mutate('manual_link', target, ['https://mediagame.by/player/future'])
        future = PlayerAccount(source='media_game', external_id='future', source_url='https://mediagame.by/player/future', nickname='Test Future')
        db.ingest(Batch(source='media_game', accounts=[future]), 'profiles', {'id': 'future'})
        assert editor.resolver().player_id(future.key) != target
    finally:
        db.close()
