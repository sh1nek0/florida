"""Observed account catalogues, including players with no collected games."""
import json
import re
from urllib.parse import parse_qsl, urlencode, urljoin, urlsplit, urlunsplit

from collector.adapters.base import SourceError
from collector.adapters.mafiauniverse import MafiaUniverseAdapter
from collector.adapters.media_game import MediaGameAdapter
from collector.schemas import Batch, PlayerAccount, SourceStatistics

SEEDS = {
    'mafiauniverse': ['https://mafiauniverse.org/Players/2026/100/1', 'https://mafiauniverse.org/Players/2024/100/1', 'https://mafiauniverse.org/Players/2025/100/1'],
    'go_mafia': ['https://gomafia.pro/rating?tab=users'],
    'media_game': ['https://mediagame.by/rating'],
    'wakeup_mafia': ['http://wakeupmafia.ru/api/getPlayersList'],
}


def is_catalogue(source, url):
    path = urlsplit(url).path
    return bool((source == 'mafiauniverse' and re.fullmatch(r'/Players(?:/\d+/\d+/\d+)?', path)) or (source == 'go_mafia' and path == '/rating') or (source == 'media_game' and path == '/rating') or (source == 'wakeup_mafia' and path == '/api/getPlayersList'))


def parse_accounts(source, page):
    batch = Batch(source=source, observed_at=page.observed_at, coverage='observed_player_catalogue', limitations=['Профиль в каталоге не означает наличие загруженных игр за выбранный период.'])
    links = set()
    if source == 'mafiauniverse':
        batch.accounts, batch.ratings = MafiaUniverseAdapter.parse_players(page)
        for anchor in page.soup.select('a[href]'):
            target = urljoin(page.url, anchor['href'])
            if urlsplit(target).hostname == 'mafiauniverse.org' and re.fullmatch(r'/Players/\d+/\d+/\d+', urlsplit(target).path):
                links.add(target)
    elif source == 'media_game':
        batch.accounts, batch.ratings = MediaGameAdapter.parse_rating(page)
    elif source == 'wakeup_mafia':
        data = json.loads(page.html)
        if not isinstance(data.get('players'), list):
            raise SourceError('schema_changed', 'Observed Wake Up player catalogue missing')
        for row in data['players']:
            identifier, nickname = row.get('id'), row.get('nickname')
            if not isinstance(identifier, str) or not identifier.startswith('user_') or not nickname:
                raise SourceError('schema_changed', 'Observed Wake Up player ID/name missing')
            batch.accounts.append(PlayerAccount(source=source, external_id=identifier, source_url=urljoin(page.url, '/profile/' + identifier), observed_at=page.observed_at, nickname=nickname, club=row.get('club') or None))
    elif source == 'go_mafia':
        script = page.soup.select_one('#__NEXT_DATA__')
        data = json.loads(script.string)['props']['pageProps']['serverData'] if script else {}
        rows = data.get('topUsers')
        if not isinstance(rows, list):
            raise SourceError('schema_changed', 'Observed Go Mafia user catalogue missing')
        # Source JS maps each real topUsers ID to /stats/<id> and uses
        # paramsSuffix=Users, hence its rendered page control means pageUsers.
        for row in rows:
            count_text = str(row['tournaments_played']).strip() if row.get('tournaments_played') is not None else ''
            tournaments = None if count_text in ('', '-', '—') else int(count_text)
            batch.accounts.append(PlayerAccount(source=source, external_id=str(row['id']), source_url=urljoin(page.url, '/stats/' + str(row['id'])), observed_at=page.observed_at, nickname=row['login'], club=row.get('title') or None, visibility='authenticated', statistics=SourceStatistics(rank=int(row['rank']) if row.get('rank') else None, tournaments=tournaments)))
        parsed = urlsplit(page.url)
        query = dict(parse_qsl(parsed.query))
        for control in page.soup.select('[class*="pagination"] div'):
            value = control.get_text(strip=True)
            if value.isdigit():
                links.add(urlunsplit((parsed.scheme, parsed.netloc, parsed.path, urlencode({**query, 'pageUsers': value}), '')))
    return batch, sorted(links)
