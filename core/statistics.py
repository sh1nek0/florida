from collections import defaultdict

from collector.schemas import Role
from core.deduplication import eligible


def empty_statistics():
    return {'games': None, 'wins': None, 'losses': None, 'win_rate': None, 'red_win_rate': None, 'black_win_rate': None, 'extra': None, 'mvp': None, 'penalties': None, 'roles': {role.value: {'games': None, 'win_rate': None} for role in Role}}


def calculate(games):
    records = defaultdict(list)
    for item in games:
        if item.conflicts or not eligible(item.game):
            continue
        for player in item.game.participants:
            records[player.account_key].append((player, player.role.team == item.game.winner))
    result = {}
    for key, entries in records.items():
        wins = sum(won for _, won in entries)
        stats = {**empty_statistics(), 'games': len(entries), 'wins': wins, 'losses': len(entries) - wins, 'win_rate': round(wins / len(entries) * 100, 2)}
        for team in ('red', 'black'):
            subset = [won for p, won in entries if p.role.team == team]
            stats[f'{team}_win_rate'] = round(sum(subset) / len(subset) * 100, 2) if subset else None
        for role in Role:
            subset = [won for p, won in entries if p.role == role]
            stats['roles'][role] = {'games': len(subset) if subset else None, 'win_rate': round(sum(subset) / len(subset) * 100, 2) if subset else None}
        # Raw extra/penalty points may use incompatible scoring systems. Keep
        # them on source game records until score-system normalization is verified.
        for field, attr in [('mvp', 'mvp')]:
            values = [getattr(p, attr) for p, _ in entries]
            # A partial sum would falsely imply complete information.
            stats[field] = sum(values) if all(value is not None for value in values) else None
        result[key] = stats
    return result
