import json
from datetime import timedelta

import pytest
from pydantic import ValidationError

from collector.schemas import Batch, Role, SourceStatistics, stable_id
from core.database import Database
from core.deduplication import deduplicate, eligible
from core.export import export
from core.identity import IdentityResolver
from core.normalization import normalize
from core.rating import recalculate
from core.statistics import calculate, empty_statistics


def test_normalization():
    assert normalize('  Ｐｌａｙｅｒ\u00a0  ЁЖ  ') == 'player ёж'


def test_nickname_match_is_only_a_candidate(account):
    other = account.model_copy(update={'source': 'media_game', 'external_id': 'other'})
    resolver = IdentityResolver()
    assert resolver.player_id(account.key) != resolver.player_id(other.key)
    candidates = resolver.candidates([account, other])
    assert len(candidates) == 1 and candidates[0].status == 'pending'


def test_manual_merge_split_and_never_merge(account):
    resolver = IdentityResolver(rules={'assignments': {'go_mafia:test-1': stable_id('player', 'confirmed'), 'media_game:other': stable_id('player', 'confirmed')}})
    assert resolver.player_id(account.key) == resolver.player_id('media_game:other')
    with pytest.raises(ValueError):
        IdentityResolver(rules={**resolver.rules, 'never_merge': [['go_mafia:test-1', 'media_game:other']]})


def test_missing_values_and_validation(account):
    assert account.statistics.games is None
    assert empty_statistics()['mvp'] is None
    with pytest.raises(ValidationError):
        SourceStatistics(games=5, wins=6)
    with pytest.raises(ValidationError):
        SourceStatistics(win_rate=101)


def test_dedup_requires_confirmed_cross_platform_identities(game):
    other = game.model_copy(update={'source': 'go_mafia', 'external_id': 'duplicate', 'participants': [p.model_copy(update={'account_key': p.account_key.replace('mafiauniverse:', 'go_mafia:')}) for p in game.participants]})
    assert len(deduplicate([game, other], IdentityResolver())) == 2
    assignments = {p.account_key.replace('mafiauniverse:', 'go_mafia:'): stable_id('player', p.account_key) for p in game.participants}
    merged = deduplicate([game, other], IdentityResolver(rules={'assignments': assignments}))
    assert len(merged) == 1 and len(merged[0].sources) == 2
    assert len(recalculate(merged)) == 10


def test_conflicting_winners_quarantined(game):
    other = game.model_copy(update={'source': 'go_mafia', 'external_id': 'copy', 'winner': 'black'})
    merged = deduplicate([game, other], IdentityResolver())
    assert len(merged) == 1 and 'winner' in merged[0].conflicts
    assert recalculate(merged) == []
    assert calculate(merged) == {}


def test_conflicting_roles_quarantined(game):
    players = [p.model_copy() for p in game.participants]
    players[0].role, players[6].role = players[6].role, players[0].role
    other = game.model_copy(update={'source': 'go_mafia', 'external_id': 'copy', 'participants': players})
    assert 'roles' in deduplicate([game, other], IdentityResolver())[0].conflicts


def test_incomplete_or_unknown_mode_not_rated(game):
    assert eligible(game)
    for changed in [game.model_copy(update={'mode': 'unknown'}), game.model_copy(update={'club': None}), game.model_copy(update={'participants': game.participants[:-1]})]:
        assert not eligible(changed)
        assert recalculate(deduplicate([changed], IdentityResolver())) == []


def test_unknown_accounts_and_ambiguous_source_ids_are_quarantined(game):
    unknown = deduplicate([game], IdentityResolver(), known_accounts=set())
    assert 'unknown_accounts' in unknown[0].conflicts
    assert recalculate(unknown) == []
    other = game.model_copy(update={'external_id': 'another-original-game'})
    ambiguous = deduplicate([game, other], IdentityResolver())
    assert 'ambiguous_same_source_ids' in ambiguous[0].conflicts
    assert recalculate(ambiguous) == []


def test_identity_collision_is_quarantined(game):
    resolver = IdentityResolver(rules={'assignments': {game.participants[0].account_key: stable_id('player', game.participants[1].account_key)}})
    canonical = deduplicate([game], resolver)
    assert 'identity_collision' in canonical[0].conflicts
    assert recalculate(canonical) == []


def test_rating_simultaneous_updates_and_team_balance(game):
    snapshots = recalculate(deduplicate([game], IdentityResolver()))
    assert len(snapshots) == 10
    assert all(s['value'] > 1500 for s in snapshots if s['player_id'] in {stable_id('player', p.account_key) for p in game.participants if p.role.team == 'red'})
    assert abs(sum(s['value'] - 1500 for s in snapshots)) < .1
    reverse = game.model_copy(update={'participants': list(reversed(game.participants))})
    assert {s['player_id']: s['value'] for s in snapshots} == {s['player_id']: s['value'] for s in recalculate(deduplicate([reverse], IdentityResolver()))}


def test_online_offline_ratings_are_separate(game):
    online = game.model_copy(update={'external_id': 'online', 'mode': 'online', 'played_at': game.played_at + timedelta(days=1)})
    snapshots = recalculate(deduplicate([game, online], IdentityResolver()))
    assert len(snapshots) == 20
    assert all(s['games'] == 1 for s in snapshots)


def test_rating_bonus_is_bounded_and_missing_is_neutral(game):
    baseline = recalculate(deduplicate([game], IdentityResolver()))
    participant = game.participants[0].model_copy(update={'extra': 100000, 'extra_scale': 1})
    bonus_game = game.model_copy(update={'participants': [participant, *game.participants[1:]]})
    bonus = recalculate(deduplicate([bonus_game], IdentityResolver()))
    pid = stable_id('player', participant.account_key)
    assert next(s['value'] for s in bonus if s['player_id'] == pid) - next(s['value'] for s in baseline if s['player_id'] == pid) == 2


def test_role_statistics_and_missing_extra(game):
    stats = calculate(deduplicate([game], IdentityResolver()))
    first = stats[stable_id('player', game.participants[0].account_key)]
    assert first['games'] == 1 and first['win_rate'] == 100
    assert first['roles'][Role.SHERIFF]['games'] is None
    assert first['extra'] is None and first['mvp'] is None


def test_database_idempotency_alias_history_and_export_privacy(tmp_path, account):
    db = Database(tmp_path / 'state.sqlite')
    batch = Batch(source='go_mafia', accounts=[account])
    for index in range(2):
        db.ingest(batch, 'ratings', {'id': str(index)})
    assert len(db.records('accounts')) == 1
    renamed = account.model_copy(update={'nickname': 'New Nick'})
    db.ingest(Batch(source='go_mafia', accounts=[renamed]), 'ratings', {'id': 'rename'})
    assert 'Test Player' in db.records('accounts')[0].aliases
    mappings = tmp_path / 'mappings'
    mappings.mkdir()
    output = tmp_path / 'public'
    result = export(db, output, mappings)
    assert result['summary']['players'] == 1 and result['summary']['verified_games'] is None
    profile = next((output / 'players').glob('*.json'))
    data = json.loads(profile.read_text(encoding='utf-8'))
    assert data['fgr']['offline'] is None and data['statistics']['games'] is None
    assert 'Test Player' in data['aliases']
    (mappings / 'privacy.json').write_text(json.dumps({'excluded_accounts': [account.key]}), encoding='utf-8')
    export(db, output, mappings)
    assert not profile.exists(), 'Old exported profiles must be removed after exclusion'
    db.close()


def test_failed_batch_preserves_cursor(tmp_path):
    db = Database(tmp_path / 'state.sqlite')
    db.ingest(Batch(source='mafiauniverse', next_url='https://mafiauniverse.org/Players/2026/25/2'), 'ratings', {'id': '1'})
    db.ingest(Batch(source='mafiauniverse', status='unavailable'), 'ratings', {'id': '2'})
    assert db.state('mafiauniverse:ratings')['next_url'].endswith('/2')
    db.close()


def test_export_refuses_unmanaged_destination(tmp_path):
    db = Database(tmp_path / 'db.sqlite')
    destination = tmp_path / 'important'
    destination.mkdir()
    (destination / 'keep.txt').write_text('keep')
    with pytest.raises(ValueError):
        export(db, destination, tmp_path / 'rules')
    assert (destination / 'keep.txt').read_text() == 'keep'
    db.close()
