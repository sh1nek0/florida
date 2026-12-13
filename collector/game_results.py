"""Parsers for observed public game HTML. No rating eligibility is implied."""
from __future__ import annotations

import re
import json
from datetime import datetime
from urllib.parse import parse_qsl, urlencode, urljoin, urlsplit, urlunsplit

from bs4 import BeautifulSoup

from collector.adapters.base import SourceError, number
from collector.schemas import Batch, PlayerAccount, ResultEvidence, ResultParticipant, Role, SourceGameResult, SourceId, Tournament

ROLES = {'Мирный': Role.CITIZEN, 'Шериф': Role.SHERIFF, 'Мафия': Role.MAFIA, 'Дон': Role.DON}
DATE = r'\b\d{2}-\d{2}-\d{4}(?:\s+\d{2}:\d{2})?\b'
MU_LIMITATIONS = ['Часовой пояс времени на странице не указан.', 'Ники без ссылок на профиль не сопоставляются с аккаунтами.']


def published_date(text):
    match = re.search(DATE, text or '')
    return datetime.strptime(match.group()[:10], '%d-%m-%Y').date() if match else None


def row_identity(cell, page):
    """Only a real /Player/<id> anchor can establish account identity."""
    for link in cell.select('a[href]'):
        target = urljoin(page.url, link['href'])
        match = re.fullmatch(r'/Player/(\d+)', urlsplit(target).path)
        if match and urlsplit(target).hostname == urlsplit(page.url).hostname:
            return {'external_id': match[1], 'source_url': target, 'account_key': f'mafiauniverse:{match[1]}'}
    return {}


def mu_listing(page):
    results = []
    for box in page.soup.select('.box_game_res[id^="game_"]'):
        link = box.select_one('a[href^="/Games/Details/"]')
        table = box.select_one('table.ended_true')
        if link is None or table is None:
            continue  # Unfinished tables are not published final results.
        identifier = urlsplit(link['href']).path.rsplit('/', 1)[-1]
        heading = box.find_previous('h5')
        event = heading.get_text(' ', strip=True) if heading else None
        if event and event.startswith('Турнир '):
            event = event[len('Турнир '):]
        direct = [node.get_text(' ', strip=True) for node in box.find_all('div', recursive=False)]
        date_text = next((re.search(DATE, text).group() for text in direct if re.search(DATE, text)), None)
        title = link.get_text(' ', strip=True)
        turn = re.search(r'Тур\s+(\S+)', title)
        desk = re.search(r'стол\s+(\S+)', title, re.I)
        participants = []
        for row in table.select('tbody tr'):
            cells = row.find_all('td', recursive=False)
            if len(cells) != 4 or not cells[0].get_text(strip=True).isdigit():
                raise SourceError('schema_changed', 'Public game result columns changed')
            tooltip = cells[3].select_one('[data-bs-title]')
            breakdown = BeautifulSoup(tooltip['data-bs-title'], 'html.parser').get_text(' · ', strip=True) if tooltip else None
            extra = re.search(r'Доп:\s*([\d.,-]+)', breakdown or '')
            penalty = re.search(r'Штраф:\s*([\d.,-]+)', breakdown or '')
            participants.append(ResultParticipant(seat=int(cells[0].get_text(strip=True)), nickname=cells[1].get_text(' ', strip=True) or None, score=number(cells[3].get_text(strip=True)), extra=number(extra[1]) if extra else None, penalty=abs(number(penalty[1])) if penalty else None, score_breakdown=breakdown, **row_identity(cells[1], page)))
        results.append(SourceGameResult(source=SourceId.MAFIAUNIVERSE, external_id=identifier, source_url=urljoin(page.url, link['href']), observed_at=page.observed_at, played_date=published_date(date_text), played_at_text=date_text, tournament_name=event, number=turn[1] if turn else None, table=desk[1] if desk else None, judge=direct[1] if len(direct) > 2 else None, participants=participants, evidence=[ResultEvidence(source_url=page.url, observed_at=page.observed_at, published_at_text=date_text)], limitations=MU_LIMITATIONS))
    return results


def mu_detail(page):
    soup = page.soup
    table = soup.select_one('table[asp-for="GamePlayers"]')
    if table is None:
        raise SourceError('schema_changed', 'Observed GamePlayers result table not found')
    headers = [th.get_text(' ', strip=True) for th in table.select('thead th')]
    if headers != ['#', 'Игрок', 'Роль', 'ПУ', 'Ci', '+', '-', 'тех', '∑']:
        raise SourceError('schema_changed', 'Public game detail columns changed')
    fields = {}
    nodes = {}
    for dt in soup.select('dl dt'):
        dd = dt.find_next_sibling('dd')
        if dd:
            label = dt.get_text(' ', strip=True)
            fields[label] = dd.get_text(' ', strip=True)
            nodes[label] = dd
    date_heading = next((h.get_text(' ', strip=True) for h in soup.select('h4') if re.search(DATE, h.get_text())), '')
    date_match = re.search(DATE, date_heading)
    date_text = date_match.group() if date_match else None
    event_link = nodes['Турнир'].select_one('a[href]') if 'Турнир' in nodes else None
    event_id = None
    if event_link and re.fullmatch(r'/Tournament/\d+', urlsplit(event_link['href']).path):
        event_id = event_link['href'].rsplit('/', 1)[-1]
    participants = []
    for row in table.select('tbody tr'):
        cells = row.find_all('td', recursive=False)
        if len(cells) != len(headers):
            raise SourceError('schema_changed', 'Public game detail row changed')
        values = [cell.get_text(' ', strip=True) for cell in cells]
        if not values[0].isdigit():
            raise SourceError('schema_changed', 'Public game seat missing')
        participants.append(ResultParticipant(seat=int(values[0]), nickname=values[1] or None, role=ROLES.get(values[2]), role_text=values[2] or None, score=number(values[8]), extra=number(values[5]), penalty=number(values[6]), score_breakdown=' · '.join(f'{label}: {value}' for label, value in zip(headers[3:], values[3:]) if value) or None, **row_identity(cells[1], page)))
    winner = {'Мафия': 'black', 'Мирные': 'red', 'Мирный': 'red', 'Город': 'red'}.get(fields.get('Победитель'))
    return SourceGameResult(source=SourceId.MAFIAUNIVERSE, external_id=urlsplit(page.url).path.rsplit('/', 1)[-1], source_url=page.url, observed_at=page.observed_at, played_date=published_date(date_text), played_at_text=date_text, tournament_name=fields.get('Турнир'), tournament_external_id=event_id, number=fields.get('Тур'), table=fields.get('Стол'), judge=fields.get('Ведущий'), winner=winner, outcome_text=fields.get('Победитель'), participants=participants, evidence=[ResultEvidence(source_url=page.url, observed_at=page.observed_at, published_at_text=date_text)], limitations=MU_LIMITATIONS)


def mu_links(page):
    """Crawl only real anchors on the researched result/catalogue routes."""
    urls = set()
    patterns = [r'/SerieOfTournaments(?:/\d+/(?:True|False)/\d+/\d+)?', r'/SerieOfTournament/\d+', r'/SerieOfTournament/Games/\d+(?:/\d+/\d+)?', r'/Games/Details/[0-9a-fA-F-]+', r'/Tournaments(?:/\d+/(?:True|False)/\d+/\d+)?', r'/Tournament/\d+', r'/Tournaments/GamesList/\d+(?:/\d+/\d+)?']
    for link in page.soup.select('a[href]'):
        target = urljoin(page.url, link['href'])
        parsed = urlsplit(target)
        target = urlunsplit((parsed.scheme, parsed.netloc, parsed.path, parsed.query, ''))
        box = link.find_parent(class_='box_game_res')
        if parsed.path.startswith('/Games/Details/') and box and not box.select_one('table.ended_true'):
            continue
        if parsed.hostname == urlsplit(page.url).hostname and any(re.fullmatch(pattern, parsed.path) for pattern in patterns):
            urls.add(target)
    return sorted(urls)


def parse_mu(page):
    path = urlsplit(page.url).path
    if path.startswith('/Games/Details/'):
        results = [mu_detail(page)]
    else:
        results = mu_listing(page)
    accounts = {}
    for result in results:
        for row in result.participants:
            if row.external_id and row.source_url and row.nickname:
                accounts[row.account_key] = PlayerAccount(source=result.source, external_id=row.external_id, source_url=row.source_url, nickname=row.nickname, observed_at=page.observed_at)
    return Batch(source=SourceId.MAFIAUNIVERSE, accounts=list(accounts.values()), game_results=results, coverage='public_game_results_partial', limitations=MU_LIMITATIONS, observed_at=page.observed_at), mu_links(page)


def parse_go(page):
    soup = page.soup
    links = set()
    profile_links = {}
    for anchor in soup.select('a[href]'):
        target = urljoin(page.url, anchor['href'])
        parsed_target = urlsplit(target)
        target = urlunsplit((parsed_target.scheme, parsed_target.netloc, parsed_target.path, parsed_target.query, ''))
        path = urlsplit(target).path
        if urlsplit(target).hostname != 'gomafia.pro':
            continue
        if re.fullmatch(r'/tournament/\d+|/tournaments', path):
            links.add(target)
        if re.fullmatch(r'/stats/\d+', path):
            profile_links[path.rsplit('/', 1)[-1]] = (target, anchor.get_text(' ', strip=True))
    batch = Batch(source=SourceId.GO_MAFIA, coverage='authenticated_page_results_partial', observed_at=page.observed_at, limitations=['Даты отдельных игр и режим не установлены по странице турнира.'])
    script = soup.select_one('script#__NEXT_DATA__')
    if script is None:
        raise SourceError('schema_changed', 'Observed tournament page state missing')
    # Deliberately ignore session, real names, social accounts and payment data.
    data = json.loads(script.string)['props']['pageProps'].get('serverData', {})
    tournament = data.get('tournament')
    if not tournament:
        # The shipped source page declares time/fsm/page URL filters; normal
        # SSR navigation was verified. Follow only page numbers rendered by its
        # pagination control, not a fabricated API or an unbounded page range.
        if urlsplit(page.url).path == '/tournaments':
            old_ids = set()
            for event in data.get('tournaments') or []:
                batch.tournaments.append(Tournament(source=batch.source, external_id=str(event['id']), source_url=urljoin(page.url, '/tournament/' + str(event['id'])), observed_at=page.observed_at, name=event['title'], start_date=event.get('date_start') or None, end_date=event.get('date_end') or None, visibility='authenticated'))
                if (event.get('date_end') or event.get('date_start') or '9999') < '2024-01-01':
                    old_ids.add(str(event['id']))
            links = {url for url in links if not (re.fullmatch(r'/tournament/\d+', urlsplit(url).path) and urlsplit(url).path.rsplit('/', 1)[-1] in old_ids)}
            parsed = urlsplit(page.url)
            query = dict(parse_qsl(parsed.query))
            for control in soup.select('[class*="pagination"] div'):
                value = control.get_text(strip=True)
                if value.isdigit():
                    links.add(urlunsplit((parsed.scheme, parsed.netloc, parsed.path, urlencode({**query, 'page': value}), '')))
        return batch, sorted(links)
    batch.tournaments.append(Tournament(source=batch.source, external_id=str(tournament['id']), source_url=page.url, observed_at=page.observed_at, name=tournament['title'], start_date=tournament.get('date_start') or None, end_date=tournament.get('date_end') or None, location=tournament.get('city_translate') or None, visibility='authenticated'))
    if str(tournament.get('is_hidden_result')) == '1' or str(tournament.get('is_partial_hidden_result')) == '1':
        batch.status = 'auth_required'
        batch.limitations = ['Источник пометил результаты турнира как скрытые. Они не импортируются из состояния страницы.']
        return batch, sorted(links)
    role_codes = {'red': Role.CITIZEN, 'sheriff': Role.SHERIFF, 'mafia': Role.MAFIA, 'don': Role.DON}
    role_labels = {'red': 'Мирный', 'sheriff': 'Шериф', 'mafia': 'Мафия', 'don': 'Дон'}
    labels = {'win': 'Победа', 'bestMove': 'ЛХ', 'compensation': 'Ci', 'extra': 'Доп', 'fine': 'Штраф', 'discipline': 'Дисциплина'}
    accounts = {}
    for round_data in data.get('games') or []:
        for game in round_data.get('game') or []:
            winner = {'city': 'red', 'mafia': 'black'}.get(game.get('win'))
            if winner is None:
                continue  # Future/unplayed tables are present in the page too.
            participants = []
            for row in game['table']:
                identifier = str(row['id'])
                profile_link = profile_links.get(identifier)
                profile_url = profile_link[0] if profile_link and profile_link[1] == row.get('login') else None
                breakdown = {item['key']: item['value'] for item in (row.get('scoreBreakdown') or {}).get('items') or []}
                participant = ResultParticipant(seat=row.get('place'), nickname=row.get('login'), external_id=identifier, source_url=profile_url, account_key=f'go_mafia:{identifier}' if profile_url else None, role=role_codes.get(row.get('role')), role_text=role_labels.get(row.get('role')), score=row.get('points'), extra=breakdown.get('extra'), penalty=abs(breakdown['fine']) if breakdown.get('fine') is not None else None, score_breakdown=' · '.join(f'{labels.get(k, k)}: {v}' for k, v in breakdown.items()) or None)
                participants.append(participant)
                if profile_url and participant.nickname:
                    accounts[participant.account_key] = PlayerAccount(source=batch.source, external_id=identifier, source_url=profile_url, nickname=participant.nickname, observed_at=page.observed_at, visibility='authenticated')
            batch.game_results.append(SourceGameResult(source=batch.source, external_id=str(game['table_id']), scope=f"tournament:{tournament['id']}:round:{round_data['gameNum']}", visibility='authenticated', source_url=page.url, observed_at=page.observed_at, tournament_name=tournament['title'], tournament_external_id=str(tournament['id']), number=str(round_data['gameNum']), table=str(game['tableNum']), judge=game.get('referee'), winner=winner, outcome_text='Мафия' if winner == 'black' else 'Мирные', participants=participants, evidence=[ResultEvidence(source_url=page.url, observed_at=page.observed_at)], limitations=batch.limitations))
    batch.accounts = list(accounts.values())
    return batch, sorted(links)


def parse_media(page, context=None):
    batch = Batch(source=SourceId.MEDIA_GAME, observed_at=page.observed_at, coverage='public_game_results_partial', limitations=['Индивидуальные даты, места за столом и ссылки аккаунтов не опубликованы в проверенной таблице.'])
    if not re.fullmatch(r'/xhr/game/\d+', urlsplit(page.url).path):
        links = set()
        for anchor in page.soup.select('a[href]'):
            parsed = urlsplit(urljoin(page.url, anchor['href']))
            if parsed.hostname == 'mediagame.by' and re.fullmatch(r'/tournaments|/tournament/[^/]+', parsed.path):
                links.add(urlunsplit((parsed.scheme, parsed.netloc, parsed.path, parsed.query, '')))
        # The source JS maps button value 2-ID to POST /xhr/game/ID.
        for button in page.soup.select('[data-action-btn][data-value]'):
            match = re.fullmatch(r'2-(\d+)', button['data-value'])
            if match:
                links.add(urljoin(page.url, '/xhr/game/' + match[1]))
        return batch, sorted(links)
    if context is None:
        raise SourceError('schema_changed', 'Result tournament context missing')
    soup = BeautifulSoup(json.loads(page.html)['results'], 'html.parser')
    table = soup.select_one('table.data-table')
    outcome = soup.select_one('[role="alert"] .text-gold')
    if table is None or outcome is None:
        batch.limitations = ['Результат игры ещё не опубликован на странице.']
        return batch, []
    headers = [th.get_text(' ', strip=True) for th in table.select('thead th')]
    if len(headers) != 14 or headers[1:6] != ['Игрок', 'Роль', 'Баллы', 'Баллы за победу', 'Баллы от судей'] or headers[-1] != 'Дисц. штрафы':
        raise SourceError('schema_changed', 'Observed Media Game result columns changed')
    participants = []
    for row in table.select('tbody tr'):
        cells = row.find_all('td', recursive=False)
        values = [cell.get_text(' ', strip=True) for cell in cells]
        if len(values) != len(headers) or not values[0].isdigit():
            raise SourceError('schema_changed', 'Observed Media Game result row changed')
        participants.append(ResultParticipant(result_rank=int(values[0]), nickname=values[1] or None, role=ROLES.get(values[2]), role_text=values[2] or None, score=number(values[3]), extra=number(values[5]), penalty=number(values[13]), score_breakdown=' · '.join(f'{label}: {value}' for label, value in zip(headers[4:], values[4:]) if value not in ('', '—', '-')) or None))
    identifier = urlsplit(page.url).path.rsplit('/', 1)[-1]
    context_soup = context.soup
    title = context_soup.select('h1')
    button = context_soup.select_one(f'[data-action-btn][data-value="2-{identifier}"]')
    number_match = re.search(r'Игра\s*№\s*(\d+)', button.get_text(' ', strip=True)) if button else None
    group = button.find_parent(class_='btn-group') if button else None
    series = group.select_one('[data-value^="1-"]') if group else None
    label = outcome.get_text(' ', strip=True)
    winner = 'black' if label.startswith('Мафия') else 'red' if label.startswith(('Мирные', 'Город')) else None
    parsed = urlsplit(context.url)
    source_url = urlunsplit((parsed.scheme, parsed.netloc, parsed.path, urlencode({**dict(parse_qsl(parsed.query)), 'game': identifier}), ''))
    batch.game_results.append(SourceGameResult(source=batch.source, external_id=identifier, source_url=source_url, observed_at=page.observed_at, tournament_name=title[-1].get_text(' ', strip=True) if title else None, number=number_match[1] if number_match else None, round=series.get_text(' ', strip=True) if series else None, winner=winner, outcome_text=label, participants=participants, evidence=[ResultEvidence(source_url=page.url, observed_at=page.observed_at), ResultEvidence(source_url=context.url, observed_at=context.observed_at)], limitations=batch.limitations))
    return batch, []
