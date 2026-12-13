"""Wake Up's public event cards, as rendered from its observed GET responses."""
from __future__ import annotations

import json
import re
from datetime import date
from urllib.parse import quote, urljoin, urlsplit

from collector.adapters.base import SourceError
from collector.schemas import Batch, PlayerAccount, ResultEvidence, ResultParticipant, Role, SourceGameResult, SourceId, Tournament

ROLES = {'мирный': Role.CITIZEN, 'шериф': Role.SHERIFF, 'мафия': Role.MAFIA, 'дон': Role.DON}
LIMITATIONS = ['Итог взят из опубликованной карточки игры; статус начисления M-Coins не определяет её завершённость.', 'created_at — дата создания записи, не дата игры; часовой пояс не опубликован.', 'Поля plus, ЖК и СК сохранены в расшифровке без пересчёта в допы и штрафы других источников.']


def demo(identifier, title):
    return str(identifier).startswith('event_demo_') or bool(re.search(r'\b(?:демо|demo)\b', title or '', re.I))


def event_tournament(identifier, data, page):
    dates = [date.fromisoformat(value[:10]) for value in data.get('dates') or [] if re.match(r'^\d{4}-\d{2}-\d{2}', value)]
    return Tournament(source=SourceId.WAKEUP_MAFIA, external_id=identifier, source_url=urljoin(page.url, '/Event/' + quote(identifier, safe='')), observed_at=page.observed_at, name=data['title'], start_date=min(dates) if dates else None, end_date=max(dates) if dates else None, location=data.get('location') or None)


def parse_wakeup(page):
    batch = Batch(source=SourceId.WAKEUP_MAFIA, observed_at=page.observed_at, coverage='public_game_results_partial', limitations=LIMITATIONS)
    data = json.loads(page.html)
    path = urlsplit(page.url).path
    if path == '/api/events':
        if not isinstance(data.get('events'), list):
            raise SourceError('schema_changed', 'Observed Wake Up event catalogue missing')
        links = []
        for event in data['events']:
            identifier = event['id']
            if demo(identifier, event.get('title')):
                continue
            batch.tournaments.append(event_tournament(identifier, event, page))
            links.append(urljoin(page.url, '/api/getEvent/' + quote(identifier, safe='')))
        return batch, sorted(set(links))
    match = re.fullmatch(r'/api/getEvent/([^/]+)', path)
    if not match or not isinstance(data.get('games'), list) or not data.get('title'):
        raise SourceError('schema_changed', 'Observed Wake Up event result structure missing')
    identifier = match[1]
    if demo(identifier, data['title']):
        batch.limitations = ['Демонстрационное событие источника исключено.']
        return batch, []
    batch.tournaments.append(event_tournament(identifier, data, page))
    batch.result_event_snapshot = identifier
    if data.get('games_are_hidden') not in (False, 0):
        batch.status = 'auth_required'
        batch.limitations = ['Игры скрыты организатором; составы и результаты не импортированы.']
        return batch, []
    accounts = {}
    for game in data['games']:
        winner = game.get('badgeColor')
        if winner not in ('red', 'black') or game.get('gameStatus') == 'CANCELLED':
            continue  # The source card explicitly labels an empty badge unplayed.
        if game.get('event_id') != identifier or not game.get('players'):
            raise SourceError('schema_changed', 'Wake Up result does not belong to its observed event')
        participants = []
        if len(game['players']) > 10:
            raise SourceError('schema_changed', 'Wake Up card participant count changed')
        for seat, row in enumerate(game['players'], 1):
            nickname = row.get('name') or None
            account_id = row.get('userId')
            profile_url = urljoin(page.url, '/profile/' + quote(account_id, safe='')) if isinstance(account_id, str) and account_id.startswith('user_') else None
            account_key = f'wakeup_mafia:{account_id}' if profile_url and nickname else None
            if account_key:
                accounts[account_key] = PlayerAccount(source=batch.source, external_id=account_id, source_url=profile_url, observed_at=page.observed_at, nickname=nickname)
            role_text = row.get('role') or None
            fields = ('plus', 'best_move', 'best_move_bonus', 'cb_bonus', 'team_win_bonus', 'fouls', 'jk', 'sk')
            breakdown = ' · '.join(f'{key}: {row[key]}' for key in fields if row.get(key) is not None and row[key] != '')
            # The public card renders seat as array index + 1. In historical
            # rows `id` can be a user ID, so it is never a seat/identity fallback.
            participants.append(ResultParticipant(seat=seat, nickname=nickname, external_id=account_id if profile_url else None, source_url=profile_url, account_key=account_key, role=ROLES.get((role_text or '').casefold()), role_text=role_text, score=row.get('points') if row.get('points') is not None else row.get('sum'), score_breakdown=breakdown or None))
        explicit_date = game.get('date') or None
        played_date = date.fromisoformat(explicit_date[:10]) if explicit_date and re.match(r'^\d{4}-\d{2}-\d{2}', explicit_date) else None
        source_url = urljoin(page.url, '/Event/' + quote(identifier, safe='') + '/Game/' + quote(game['id'], safe='') + '?mode=view')
        creation = f"created_at: {game['created_at']}" if game.get('created_at') else None
        batch.game_results.append(SourceGameResult(source=batch.source, external_id=game['id'], source_url=source_url, observed_at=page.observed_at, played_date=played_date, played_at_text=explicit_date, tournament_name=data['title'], tournament_external_id=identifier, number=str(game['roundNumber']) if game.get('roundNumber') is not None else None, round=str(game['roundNumber']) if game.get('roundNumber') is not None else None, table=str(game['tableNumber']) if game.get('tableNumber') is not None else None, judge=game.get('judge_nickname') or None, winner=winner, outcome_text='Победа мирных' if winner == 'red' else 'Победа мафии', participants=participants, evidence=[ResultEvidence(source_url=page.url, observed_at=page.observed_at, published_at_text=creation)], limitations=LIMITATIONS))
    batch.accounts = list(accounts.values())
    return batch, []
