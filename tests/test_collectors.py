from datetime import datetime, timezone

import httpx
import pytest
import asyncio
import time

from collector.adapters.base import Page, PublicClient, SourceError, next_page, robots_allowed
from collector.adapters.go_mafia import GoMafiaAdapter
from collector.adapters.mafiauniverse import MafiaUniverseAdapter
from collector.adapters.media_game import MediaGameAdapter
from collector.adapters.polemica import PolemicaAdapter


def test_robots_longest_rule_and_wildcards():
    robots = 'User-agent: *\nAllow: /\nDisallow: /api/\nDisallow: /*?token\nAllow: /api/public$'
    assert not robots_allowed(robots, 'https://gomafia.pro/api/secret')
    assert robots_allowed(robots, 'https://gomafia.pro/api/public')
    assert not robots_allowed(robots, 'https://gomafia.pro/ratings?token=secret')
    assert robots_allowed(robots, 'https://gomafia.pro/')


def test_robots_product_group():
    robots = 'User-agent: *\nAllow: /\nUser-agent: FloridaCollector\nDisallow: /'
    assert not robots_allowed(robots, 'https://gomafia.pro/')
    narrower = 'User-agent: Florida\nAllow: /public/\nUser-agent: FloridaCollector\nDisallow: /'
    assert not robots_allowed(narrower, 'https://gomafia.pro/public/')


async def test_public_client_enforces_robots_and_never_requests_api(tmp_path):
    paths = []
    def handle(request):
        paths.append(request.url.path)
        return httpx.Response(200, text='User-agent: *\nDisallow: /api/' if request.url.path == '/robots.txt' else '<h1>public</h1>')
    client = PublicClient('https://gomafia.pro/', tmp_path, delay=0, transport=httpx.MockTransport(handle))
    with pytest.raises(SourceError) as error:
        await client.get('/api/private')
    assert error.value.status == 'robots_blocked' and paths == ['/robots.txt']
    await client.close()


async def test_no_auth_redirect_bypass(tmp_path):
    paths = []
    def handle(request):
        paths.append(request.url.path)
        return httpx.Response(200, text='User-agent: *\nAllow: /') if request.url.path == '/robots.txt' else httpx.Response(302, headers={'location': '/login'})
    client = PublicClient('https://gomafia.pro/', tmp_path, delay=0, transport=httpx.MockTransport(handle))
    with pytest.raises(SourceError) as error:
        await client.get('/stats/1')
    assert error.value.status == 'auth_required' and '/login' not in paths
    await client.close()


async def test_failed_robots_closes_access(tmp_path):
    client = PublicClient('https://gomafia.pro/', tmp_path, delay=0, transport=httpx.MockTransport(lambda request: httpx.Response(500)))
    with pytest.raises(SourceError) as error:
        await client.get('/')
    assert error.value.status == 'robots_blocked'
    await client.close()


async def test_cache_preserves_observation_and_blocks_external_url(tmp_path):
    requests = []
    def handle(request):
        requests.append(request.url.path)
        return httpx.Response(200, text='User-agent: *\nAllow: /' if request.url.path == '/robots.txt' else '<h1>public</h1>')
    client = PublicClient('https://gomafia.pro/', tmp_path, delay=0, transport=httpx.MockTransport(handle))
    first = await client.get('/')
    second = await client.get('/')
    assert first.observed_at == second.observed_at and requests == ['/robots.txt', '/']
    with pytest.raises(SourceError):
        await client.get('https://example.org/')
    with pytest.raises(SourceError):
        await client.get('https://gomafia.pro:8443/')
    await client.close()


async def test_polemica_does_not_make_requests():
    class NoNetwork:
        def __getattr__(self, _):
            raise AssertionError('Network must never be accessed')
    batch = await PolemicaAdapter().collect(NoNetwork(), 'ratings', datetime.now(timezone.utc), None, 1)
    assert batch.status == 'policy_blocked' and batch.accounts == []


def test_verified_go_mafia_structure_with_synthetic_content():
    # Minimal structure observed on the live source. No copied personal fields.
    html = '''<table><thead><tr><th>Игрок</th><th></th><th>Турниры</th><th>Баллы</th><th>ELO</th></tr></thead><tbody><tr><td>1</td><td><a href="/stats/1">Test A</a><span class="ws-nowrap">Test Club</span></td><td>12</td><td>123</td><td>2 345</td></tr></tbody></table>'''
    accounts, ratings = GoMafiaAdapter.parse_players(Page(html, 'https://gomafia.pro/', datetime.now(timezone.utc)))
    assert accounts[0].club == 'Test Club'
    assert accounts[0].statistics.games is None
    assert {r.system: r.value for r in ratings} == {'points': 123, 'ELO': 2345}


def test_verified_mafiauniverse_structure_with_synthetic_content():
    html = '''<table><tr><td><a href="/Player/1">Test A</a><div><i class="fa-people-group"></i> Test Club</div><div><i class="fa-location-pin"></i> Test City</div><div class="text-center text_place_1">1</div><div class="text-center text-dark small">123,45</div></td></tr></table>'''
    accounts, ratings = MafiaUniverseAdapter.parse_players(Page(html, 'https://mafiauniverse.org/Players', datetime.now(timezone.utc)))
    assert accounts[0].statistics.rank == 1
    assert ratings[0].value == 123.45
    assert 'каталога' in ratings[0].system
    assert accounts[0].nickname == 'Test A'


def test_schema_drift_is_an_error():
    with pytest.raises(SourceError):
        GoMafiaAdapter.parse_players(Page('<p>No data</p>', 'https://gomafia.pro/', datetime.now(timezone.utc)))


def test_observed_media_game_absolute_links_and_source_statistics():
    html = '''<table><thead><tr><th></th><th>Игрок</th><th>Рейтинг</th><th>Игры</th><th>Победы</th><th>Побед, %</th><th>Ср. доп. балл</th><th>Кол. штрафов</th></tr></thead><tbody><tr><td>1</td><td><a href="https://mediagame.by/player/test-a">Test A</a></td><td>1750</td><td>100</td><td>51</td><td>51%</td><td>2.7</td><td>—</td></tr></tbody></table>'''
    accounts, ratings = MediaGameAdapter.parse_rating(Page(html, 'https://mediagame.by/rating', datetime.now(timezone.utc)))
    assert accounts[0].statistics.games == 100
    assert accounts[0].statistics.wins == 51
    assert accounts[0].statistics.penalties_count is None
    assert accounts[0].statistics.rank == 1
    assert ratings[0].system == 'MSL' and ratings[0].value == 1750


def test_pagination_follows_only_observed_next_links():
    page = Page('<a href="/tournaments?page=4">4</a><a href="/tournaments?page=2">2</a><a href="https://other.invalid/tournaments?page=3">3</a>', 'https://mediagame.by/tournaments', datetime.now(timezone.utc))
    assert next_page(page.soup, page.url, '/tournaments') == 'https://mediagame.by/tournaments?page=2'


async def test_verified_media_game_result_post_is_read_only_scoped_and_respects_robots(tmp_path):
    requests = []
    def handle(request):
        requests.append((request.method, request.url.path))
        if request.url.path == '/robots.txt':
            return httpx.Response(200, text='User-agent: *\nAllow: /')
        if request.url.path == '/tournament/test':
            return httpx.Response(200, text='<meta name="csrf-token" content="test-anonymous-csrf">', headers={'set-cookie': 'test_session=anonymous; Path=/; Secure'})
        assert request.headers['x-csrf-token'] == 'test-anonymous-csrf'
        assert 'test_session=anonymous' in request.headers['cookie']
        return httpx.Response(200, text='{"results":"<table></table>"}')
    client = PublicClient('https://mediagame.by/', tmp_path, delay=0, transport=httpx.MockTransport(handle))
    await client.post_result('/xhr/game/1', context_url='https://mediagame.by/tournament/test')
    assert requests == [('GET', '/robots.txt'), ('GET', '/tournament/test'), ('POST', '/xhr/game/1')]
    with pytest.raises(SourceError):
        await client.post_result('/account/delete')
    await client.close()


async def test_plain_http_is_allowed_only_for_the_exact_wakeup_origin(tmp_path):
    client = PublicClient('http://wakeupmafia.ru/', tmp_path / 'wake', delay=0)
    try:
        client.validate_url('http://wakeupmafia.ru/api/events')
        client.validate_url('http://wakeupmafia.ru:80/api/events')
        for url in ('https://wakeupmafia.ru/', 'http://www.wakeupmafia.ru/', 'http://wakeupmafia.ru:443/', 'http://wakeupmafia.ru:0/', 'http://wakeupmafia.ru:bad/', 'http://@wakeupmafia.ru/', 'http://wakeupmafia.ru.example.org/'):
            with pytest.raises(SourceError) as error:
                client.validate_url(url)
            assert error.value.status == 'policy_blocked'
    finally:
        await client.close()
    other = PublicClient('http://gomafia.pro/', tmp_path / 'other')
    try:
        with pytest.raises(SourceError):
            other.validate_url('http://gomafia.pro/')
    finally:
        await other.close()


async def test_wakeup_http_still_enforces_robots_and_redirect_origin(tmp_path):
    requests = []
    def handle(request):
        requests.append(str(request.url))
        if request.url.path == '/robots.txt':
            return httpx.Response(200, text='User-agent: *\nDisallow: /private')
        return httpx.Response(302, headers={'location': 'http://wakeupmafia.ru:8080/api/events'})
    client = PublicClient('http://wakeupmafia.ru/', tmp_path, delay=0, transport=httpx.MockTransport(handle))
    try:
        with pytest.raises(SourceError) as error:
            await client.get('/private')
        assert error.value.status == 'robots_blocked'
        with pytest.raises(SourceError) as error:
            await client.get('/api/events')
        assert error.value.status == 'policy_blocked'
        assert requests == ['http://wakeupmafia.ru/robots.txt', 'http://wakeupmafia.ru/api/events']
    finally:
        await client.close()


async def test_separate_clients_share_the_same_source_request_interval(tmp_path):
    observed = []
    def handle(request):
        observed.append(time.monotonic())
        return httpx.Response(200, text='public')
    clients = [PublicClient('https://example.test/', tmp_path / str(i), delay=.06, transport=httpx.MockTransport(handle), rate_dir=tmp_path / 'rate') for i in range(2)]
    try:
        await asyncio.gather(*(client._request('https://example.test/') for client in clients))
        assert len(observed) == 2 and observed[1] - observed[0] >= .05
    finally:
        for client in clients:
            await client.close()
