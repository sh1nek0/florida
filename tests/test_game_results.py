"""Minimal anonymous fixtures follow HTML/state structures observed on source."""
import json
from datetime import datetime, timezone

import pytest

from collector.adapters.base import Page
from collector.game_results import mu_listing, mu_detail, parse_go, parse_media
from collector.schemas import Batch, SourceGameResult, ResultParticipant
from core.database import Database, merge_result
from core.export import export

OBSERVED = datetime(2026, 12, 13, tzinfo=timezone.utc)


def go_page(*, hidden='0', winner='mafia', event='1', games=True):
    data = {'tournament': {'id': event, 'title': 'Test Tournament', 'date_start': '2026-12-12', 'date_end': '2026-12-13', 'is_hidden_result': hidden, 'is_partial_hidden_result': '0'}, 'games': [{'gameNum': 1, 'game': [{'table_id': 10, 'tableNum': 1, 'win': winner, 'referee': 'Test Judge', 'table': [{'id': 42, 'place': 1, 'login': 'Test A', 'role': 'red', 'points': 0, 'scoreBreakdown': {'items': [{'key': 'extra', 'value': 0}, {'key': 'fine', 'value': -0.2}]}}]}]}] if games else None}
    state = {'props': {'pageProps': {'serverData': data, 'session': {'login': 'SECRET', 'email': 'NEVER EXPORT'}}}}
    return Page('<a href="/stats/42">Test A</a><script id="__NEXT_DATA__" type="application/json">' + json.dumps(state) + '</script>', f'https://gomafia.pro/tournament/{event}', OBSERVED)


def test_go_completed_results_preserve_zeros_account_ids_and_no_invented_game_date():
    batch, _ = parse_go(go_page())
    result = batch.game_results[0]
    assert result.winner == 'black' and result.external_id == '10'
    assert result.played_date is None and result.played_at_text is None
    assert result.visibility == 'authenticated'
    participant = result.participants[0]
    assert participant.score == 0 and participant.extra == 0 and participant.penalty == .2
    assert participant.account_key == 'go_mafia:42' and participant.role == 'citizen'
    assert batch.accounts[0].visibility == 'authenticated'
    assert 'SECRET' not in batch.model_dump_json() and 'NEVER EXPORT' not in batch.model_dump_json()


@pytest.mark.parametrize('winner', ['', 'future-code'])
def test_go_unfinished_or_unrecognized_outcomes_are_not_completed_games(winner):
    batch, _ = parse_go(go_page(winner=winner))
    assert not batch.game_results


def test_hidden_results_and_future_tournaments_are_not_imported():
    batch, _ = parse_go(go_page(hidden='1'))
    assert batch.status == 'auth_required' and not batch.game_results
    assert not parse_go(go_page(games=False))[0].game_results


def test_go_historical_result_without_breakdown_keeps_points_and_null_extras():
    page = go_page()
    soup = page.soup
    state = json.loads(soup.select_one('#__NEXT_DATA__').string)
    state['props']['pageProps']['serverData']['games'][0]['game'][0]['table'][0]['scoreBreakdown'] = None
    soup.select_one('#__NEXT_DATA__').string = json.dumps(state)
    batch, _ = parse_go(Page(str(soup), page.url, page.observed_at))
    row = batch.game_results[0].participants[0]
    assert row.score == 0 and row.extra is None and row.penalty is None


def test_source_ids_scoped_to_event_and_authenticated_data_stays_out_of_public_export(tmp_path):
    database = Database(tmp_path / 'db.sqlite')
    try:
        for index, event in enumerate(('1', '2')):
            batch, _ = parse_go(go_page(event=event))
            database.ingest(batch, 'games', {'id': str(index)})
        # A re-fetch updates instead of duplicating, including across restart.
        database.ingest(parse_go(go_page(event='1'))[0], 'games', {'id': 'again'})
        assert len(database.records('game_results')) == 2
        manifest = export(database, tmp_path / 'public', tmp_path / 'maps')
        assert manifest['summary']['game_results'] == 0 and manifest['summary']['players'] == 0
        assert not database.records('games')  # No partial observation enters FGR.
        local = export(database, tmp_path / 'local', tmp_path / 'maps', include_authenticated=True)
        assert local['summary']['game_results'] == 2 and local['summary']['verified_games'] is None
        profile = json.loads(next((tmp_path / 'local' / 'players').glob('*.json')).read_text(encoding='utf-8'))
        assert profile['result_statistics'][0]['decided_games'] == 2
        assert profile['result_statistics'][0]['win_rate'] == 0
    finally:
        database.close()


def test_sparse_refresh_does_not_remove_detail_or_merge_nickname_into_account():
    old = SourceGameResult(source='mafiauniverse', external_id='id', source_url='https://mafiauniverse.org/Games/Details/id', winner='red', participants=[ResultParticipant(seat=1, nickname='Test A', role='citizen', score=0)])
    sparse = old.model_copy(update={'winner': None, 'participants': [ResultParticipant(seat=1, nickname='Test A', score=None)]})
    result = merge_result(old, sparse)
    assert result.winner == 'red' and result.participants[0].role == 'citizen' and result.participants[0].score == 0
    assert result.participants[0].account_key is None


def test_mu_listing_saves_unknown_roles_and_empty_scores_as_null():
    html = '''<h5>Турнир Test Tournament</h5><div class="box_game_res" id="game_id"><div><a href="/Games/Details/id">Тур 1 стол 2</a></div><div>Test Judge</div><div>01-09-2026 14:28</div><table class="ended_true"><tbody><tr><td>1</td><td>Test A</td><td></td><td><a data-bs-title="Доп: 0&lt;/br&gt;Штраф: -0,2">-0,2</a></td></tr><tr><td>2</td><td>Test B</td><td></td><td></td></tr></tbody></table></div>'''
    results = mu_listing(Page(html, 'https://mafiauniverse.org/SerieOfTournament/Games/1', OBSERVED))
    assert results[0].participants[0].extra == 0 and results[0].participants[0].penalty == .2
    assert results[0].participants[0].account_key is None and results[0].participants[0].role is None
    assert results[0].participants[1].score is None
    assert results[0].played_date.isoformat() == '2026-09-01'
    assert results[0].played_at_text == '01-09-2026 14:28' and results[0].winner is None


def test_go_catalogue_follows_only_rendered_pagination_controls():
    state = {'props': {'pageProps': {'serverData': {'tournaments': [], 'urlParams': {'page': 1}}}}}
    html = '<div class="Pagination_pagination__test"><div>1</div><div>2</div><div>…</div><div>192</div></div><script id="__NEXT_DATA__">' + json.dumps(state) + '</script>'
    _, links = parse_go(Page(html, 'https://gomafia.pro/tournaments?time=finished&fsm=all', OBSERVED))
    assert 'https://gomafia.pro/tournaments?time=finished&fsm=all&page=2' in links
    assert len(links) == 3


def test_media_points_order_is_not_seating_and_dashes_are_not_invented_zeros():
    headers = ['', 'Игрок', 'Роль', 'Баллы', 'Баллы за победу', 'Баллы от судей', 'ЛХ', 'Ci', 'Инфо', 'ППК', 'Удаления', 'ЖК', 'CК', 'Дисц. штрафы']
    values = ['1', 'Test A', 'Дон', '6.75', '2.50', '4.25', '—', '—', '—', '—', '—', '—', '—', '—']
    html = '<div role="alert"><span class="text-gold">Мафия (3 в 3)</span></div><table class="data-table"><thead><tr>' + ''.join('<th>'+v+'</th>' for v in headers) + '</tr></thead><tbody><tr>'+ ''.join('<td>'+v+'</td>' for v in values) + '</tr></tbody></table>'
    context = Page('<h1>Test Tournament</h1><div class="btn-group"><button data-value="1-1">Серия 1</button><button data-action-btn data-value="2-10">Игра №1</button></div>', 'https://mediagame.by/tournament/test', OBSERVED)
    batch, _ = parse_media(Page(json.dumps({'results': html}), 'https://mediagame.by/xhr/game/10', OBSERVED), context)
    game = batch.game_results[0]
    participant = game.participants[0]
    assert game.winner == 'black' and str(game.source_url) == 'https://mediagame.by/tournament/test?game=10'
    assert participant.seat is None and participant.result_rank == 1
    assert participant.score == 6.75 and participant.extra == 4.25 and participant.penalty is None
    assert participant.account_key is None and game.played_date is None
    assert len(merge_result(game, game).participants) == 1
