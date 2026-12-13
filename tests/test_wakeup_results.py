"""Anonymous fixtures following observed Wake Up public event responses."""
import json
from datetime import datetime, timezone

from collector.adapters.base import Page
from collector.wakeup_results import parse_wakeup
from core.database import Database
from core.export import export


def page(data, path='/api/getEvent/event_test'):
    return Page(json.dumps(data), 'http://wakeupmafia.ru' + path, datetime.now(timezone.utc))


def event(**changes):
    return {'title': 'Test Tournament', 'dates': ['2026-11-21'], 'games_are_hidden': False, 'games': [{'id': 'event_test_r1_t1', 'event_id': 'event_test', 'badgeColor': 'red', 'created_at': '2026-11-19T17:03:53', 'roundNumber': 1, 'tableNumber': 1, 'players': [{'id': 1, 'userId': 'user_test', 'name': 'Test A', 'role': 'мирный', 'sum': 0, 'plus': 0, 'jk': 1, 'sk': 0}, {'id': 2, 'name': 'Test A', 'role': 'дон', 'sum': None}]}], **changes}


def test_wakeup_public_card_preserves_source_fields_without_inventing_date_or_penalty():
    batch, links = parse_wakeup(page(event()))
    game = batch.game_results[0]
    first, second = game.participants
    assert game.external_id == 'event_test_r1_t1' and game.winner == 'red'
    assert game.played_date is None and game.played_at_text is None
    assert game.evidence[0].published_at_text == 'created_at: 2026-11-19T17:03:53'
    assert str(game.source_url).endswith('/Event/event_test/Game/event_test_r1_t1?mode=view')
    assert first.account_key == 'wakeup_mafia:user_test' and first.seat == 1
    assert first.score == 0 and first.extra is None and first.penalty is None
    assert 'jk: 1' in first.score_breakdown and 'plus: 0' in first.score_breakdown
    assert second.score is None and second.account_key is None
    assert len(batch.accounts) == 1 and not batch.games and links == []


def test_wakeup_hidden_unplayed_and_cancelled_games_are_excluded():
    batch, links = parse_wakeup(page(event(games_are_hidden=True)))
    assert batch.status == 'auth_required' and not batch.game_results and not batch.accounts and not links
    unknown = event()
    del unknown['games_are_hidden']
    assert not parse_wakeup(page(unknown))[0].game_results
    for badge in (None, '', 'future'):
        data = event()
        data['games'][0]['badgeColor'] = badge
        assert not parse_wakeup(page(data))[0].game_results
    data = event()
    data['games'][0]['gameStatus'] = 'CANCELLED'
    assert not parse_wakeup(page(data))[0].game_results


def test_wakeup_legacy_published_result_does_not_depend_on_wallet_finalization():
    data = event()
    data['games'][0]['gameStatus'] = 'DRAFT'
    assert len(parse_wakeup(page(data))[0].game_results) == 1


def test_wakeup_historical_row_id_is_not_confused_with_the_rendered_seat():
    data = event()
    data['games'][0]['players'][0]['id'] = 'user_test'
    data['games'][0]['players'][1]['id'] = 99
    rows = parse_wakeup(page(data))[0].game_results[0].participants
    assert [row.seat for row in rows] == [1, 2]
    assert rows[0].account_key == 'wakeup_mafia:user_test'
    assert rows[1].account_key is None


def test_wakeup_catalogue_follows_only_observed_ids_and_skips_source_demo_events():
    data = {'events': [{'id': 'event_test', 'title': 'Test Tournament', 'dates': ['2026-11-21']}, {'id': 'event_demo_test', 'title': 'Demo fixture'}, {'id': 'event_other', 'title': 'Кубок (демо)'}]}
    batch, links = parse_wakeup(page(data, '/api/events'))
    assert links == ['http://wakeupmafia.ru/api/getEvent/event_test']
    assert len(batch.tournaments) == 1 and batch.tournaments[0].start_date.isoformat() == '2026-11-21'
    assert not batch.game_results


def test_wakeup_refresh_retracts_hidden_or_unpublished_results_from_database_and_export(tmp_path):
    database = Database(tmp_path / 'db.sqlite')
    try:
        for i, data in enumerate((event(), event(games=[]), event(), event(games_are_hidden=True))):
            batch, _ = parse_wakeup(page(data))
            database.ingest(batch, 'games', {'id': str(i)})
            assert len(database.records('game_results')) == (1 if i % 2 == 0 else 0)
            manifest = export(database, tmp_path / 'output', tmp_path / 'maps')
            assert manifest['summary']['game_results'] == (1 if i % 2 == 0 else 0)
    finally:
        database.close()
