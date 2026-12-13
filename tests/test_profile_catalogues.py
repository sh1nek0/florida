import json
from datetime import datetime, timezone

from collector.adapters.base import Page
from collector.profiles import parse_accounts
from collector.game_results import mu_links


def test_wakeup_catalogue_preserves_zero_game_profiles_without_private_fields():
    page = Page(json.dumps({'players': [{'id': 'user_test', 'nickname': 'Test A', 'club': 'Test Club', 'game_count': 0, 'photoUrl': 'NEVER IMPORT'}]}), 'http://wakeupmafia.ru/api/getPlayersList', datetime.now(timezone.utc))
    batch, links = parse_accounts('wakeup_mafia', page)
    assert len(batch.accounts) == 1 and not batch.game_results and not links
    assert batch.accounts[0].external_id == 'user_test'
    assert 'NEVER IMPORT' not in batch.model_dump_json()


def test_go_user_pagination_uses_observed_controls_and_verified_users_suffix():
    data = {'props': {'pageProps': {'serverData': {'topUsers': [{'id': '42', 'login': 'Test A', 'rank': '11', 'tournaments_played': '0'}]}}}}
    page = Page('<div class="Pagination_pagination"><div>1</div><div>2</div><div>…</div><div>5</div></div><script id="__NEXT_DATA__">' + json.dumps(data) + '</script>', 'https://gomafia.pro/rating?tab=users', datetime.now(timezone.utc))
    batch, links = parse_accounts('go_mafia', page)
    assert len(links) == 3 and 'https://gomafia.pro/rating?tab=users&pageUsers=2' in links
    assert batch.accounts[0].statistics.tournaments == 0 and batch.accounts[0].visibility == 'authenticated'


def test_mu_archive_link_discovery_stays_with_observed_catalogue_routes():
    page = Page('<a href="/SerieOfTournaments/2024/False/25/2">2</a><a href="/Tournaments/2024/False/25/1">Archive</a><a href="/Tournaments/GamesList/42">Games</a><a href="https://other.invalid/Tournament/99">Other</a>', 'https://mafiauniverse.org/', datetime.now(timezone.utc))
    links = mu_links(page)
    assert len(links) == 3 and all(url.startswith('https://mafiauniverse.org/') for url in links)


def test_go_catalogue_keeps_a_profile_with_blank_tournament_count_as_unknown():
    state = {'props': {'pageProps': {'serverData': {'topUsers': [{'id': '42', 'login': 'Test A', 'rank': '10040', 'tournaments_played': ''}]}}}}
    batch, _ = parse_accounts('go_mafia', Page('<script id="__NEXT_DATA__">' + json.dumps(state) + '</script>', 'https://gomafia.pro/rating?tab=users&pageUsers=1004', datetime.now(timezone.utc)))
    assert len(batch.accounts) == 1 and batch.accounts[0].statistics.tournaments is None
