from collections import defaultdict

from collector.schemas import stable_id
from core.deduplication import eligible

VERSION = '0.1.0'
INITIAL = 1500.0
PROVISIONAL_GAMES = 30


def recalculate(games):
    ratings = defaultdict(lambda: INITIAL)
    counts = defaultdict(int)
    snapshots = []
    for item in sorted(games, key=lambda g: (g.game.played_at, g.id)):
        game = item.game
        if item.conflicts or not eligible(game):
            continue
        teams = {team: [p for p in game.participants if p.role.team == team] for team in ('red', 'black')}
        means = {team: sum(ratings[(game.mode, p.account_key)] for p in players) / len(players) for team, players in teams.items()}
        red_expected = 1 / (1 + 10 ** (max(-4000, min(4000, means['black'] - means['red'])) / 400))
        updates = []
        for player in game.participants:
            key = (game.mode, player.account_key)
            expected = red_expected if player.role.team == 'red' else 1 - red_expected
            k = 32 if counts[key] < PROVISIONAL_GAMES else 24
            delta = k * (int(player.role.team == game.winner) - expected) * 5 / len(teams[player.role.team])
            if player.extra is not None and player.extra_scale is not None:
                delta += max(-1, min(1, player.extra / player.extra_scale)) * 2
            updates.append((key, delta))
        for key, delta in updates:
            ratings[key] += delta
            counts[key] += 1
            snapshots.append({'id': stable_id('fgr', f'{VERSION}:{item.id}:{key}'), 'player_id': key[1], 'pool': key[0], 'value': round(ratings[key], 2), 'games': counts[key], 'provisional': counts[key] < PROVISIONAL_GAMES, 'played_at': game.played_at.isoformat(), 'game_id': item.id, 'source_url': str(game.source_url), 'version': VERSION})
    return snapshots
