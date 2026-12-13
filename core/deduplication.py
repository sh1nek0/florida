import hashlib
import json
from collections import Counter
from dataclasses import dataclass, field

from collector.schemas import Game, Role
from core.normalization import normalize


def eligible(game: Game) -> bool:
    roles = Counter(p.role for p in game.participants)
    return (len({p.account_key for p in game.participants}) == 10
            and roles == {Role.CITIZEN: 6, Role.SHERIFF: 1, Role.MAFIA: 2, Role.DON: 1}
            and game.mode in ('online', 'offline')
            and all([game.tournament_name, game.club, game.number, game.table, game.round]))


@dataclass
class CanonicalGame:
    id: str
    game: Game
    sources: list[dict] = field(default_factory=list)
    conflicts: list[str] = field(default_factory=list)

    def to_dict(self):
        return {'id': self.id, 'game': self.game.model_dump(mode='json'), 'sources': self.sources, 'conflicts': self.conflicts, 'eligible': eligible(self.game) and not self.conflicts}


def deduplicate(games: list[Game], resolver, known_accounts: set[str] | None = None) -> list[CanonicalGame]:
    grouped = {}
    for original in sorted(games, key=lambda g: (g.played_at, g.key)):
        game = original.model_copy(update={'participants': [p.model_copy(update={'account_key': resolver.player_id(p.account_key)}) for p in original.participants]})
        event = [game.played_at.date().isoformat(), game.mode, normalize(game.tournament_name), normalize(game.club or ''), game.number, game.table, game.round, sorted(p.account_key for p in game.participants)]
        # Incomplete events are never merged across platforms or rated.
        if not eligible(game):
            event.append(original.key)
        identity = hashlib.sha256(json.dumps(event, sort_keys=True).encode()).hexdigest()[:32]
        provenance = {'source': original.source, 'external_id': original.external_id, 'url': str(original.source_url)}
        if identity not in grouped:
            grouped[identity] = CanonicalGame(identity, game, [provenance])
        else:
            existing = grouped[identity]
            if any(s['source'] == original.source and s['external_id'] != original.external_id for s in existing.sources):
                existing.conflicts.append('ambiguous_same_source_ids')
            existing.sources.append(provenance)
            if existing.game.winner != game.winner:
                existing.conflicts.append('winner')
            original_roles = {p.account_key: p.role for p in existing.game.participants}
            if original_roles != {p.account_key: p.role for p in game.participants}:
                existing.conflicts.append('roles')
            # Keep source extras separately; never select a favorable platform's bonus.
            extras = {p.account_key: (p.extra, p.extra_scale, p.penalty, p.mvp) for p in existing.game.participants}
            if extras != {p.account_key: (p.extra, p.extra_scale, p.penalty, p.mvp) for p in game.participants}:
                existing.conflicts.append('additional_statistics')
        if known_accounts is not None and any(p.account_key not in known_accounts for p in original.participants):
            grouped[identity].conflicts.append('unknown_accounts')
        if len({p.account_key for p in game.participants}) != len(game.participants):
            grouped[identity].conflicts.append('identity_collision')
    return sorted(grouped.values(), key=lambda item: (item.game.played_at, item.id))


def deduplicate_tournaments(tournaments):
    groups = {}
    for item in tournaments:
        # No dates or club means insufficient evidence; preserve the source identity.
        key = (normalize(item.name), item.start_date, item.end_date, normalize(item.club or ''), item.mode)
        if not item.start_date or not item.club or item.mode == 'unknown':
            key = (item.key,)
        if key not in groups:
            groups[key] = {**item.model_dump(mode='json'), 'id': hashlib.sha256(str(key).encode()).hexdigest()[:32], 'sources': []}
        groups[key]['sources'].append({'source': item.source, 'url': str(item.source_url), 'external_id': item.external_id})
    return list(groups.values())
