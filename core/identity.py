import json
from collections import defaultdict
from pathlib import Path
from uuid import UUID
from urllib.parse import urlsplit, urlunsplit

from collector.schemas import IdentityMatch, PlayerAccount, stable_id
from core.normalization import normalize


def canonical_profile_url(url):
    value = urlsplit(url)
    return urlunsplit((value.scheme.lower(), value.netloc.lower().replace('www.mafiauniverse.org', 'mafiauniverse.org'), value.path.rstrip('/'), '', ''))


def result_row_id(result, row, index):
    position = f'seat:{row.seat}' if row.seat is not None else f'row:{index}'
    return stable_id('result_row', f'{result.key}:{position}:{row.nickname or ""}')


class IdentityResolver:
    def __init__(self, path: Path | None = None, rules: dict | None = None, overlay: Path | None = None):
        self.rules = rules if rules is not None else (json.loads(path.read_text(encoding='utf-8')) if path and path.exists() else {})
        if overlay and overlay.exists():
            extra = json.loads(overlay.read_text(encoding='utf-8'))
            self.rules = {**self.rules, **extra, **{key: {**self.rules.get(key, {}), **extra.get(key, {})} for key in ('assignments', 'names', 'redirects', 'links', 'result_rows')}, 'never_merge': [*self.rules.get('never_merge', []), *extra.get('never_merge', [])]}
        self.assignments = self.rules.get('assignments', {})
        for value in self.assignments.values():
            UUID(value)
        for left, right in self.rules.get('never_merge', []):
            if self.player_id(left) == self.player_id(right):
                raise ValueError(f'Identity assignment violates never_merge: {left}, {right}')

    def player_id(self, account_key: str) -> str:
        return self.assignments.get(account_key, stable_id('player', account_key))

    def display_name(self, player_id: str, fallback: str) -> str:
        return self.rules.get('names', {}).get(player_id, fallback)

    def bind_accounts(self, accounts):
        # A user-confirmed exact profile URL is independent identity evidence.
        # Nicknames are never used to bind newly discovered source accounts.
        for account in accounts:
            link = self.rules.get('links', {}).get(canonical_profile_url(str(account.source_url)))
            if link and account.key not in self.assignments:
                forbidden = any(account.key in pair and any(other != account.key and self.player_id(other) == link['player_id'] for other in pair) for pair in self.rules.get('never_merge', []))
                if forbidden:
                    continue
                previous = self.player_id(account.key)
                self.assignments[account.key] = link['player_id']
                self.rules.setdefault('redirects', {})[previous] = link['player_id']

    def candidates(self, accounts: list[PlayerAccount]) -> list[IdentityMatch]:
        groups = defaultdict(list)
        for account in accounts:
            for name in set([account.nickname, *account.aliases]):
                groups[normalize(name)].append(account)
        output, seen = [], set()
        forbidden = {frozenset(pair) for pair in self.rules.get('never_merge', [])}
        for group in groups.values():
            for index, left in enumerate(group):
                for right in group[index + 1:]:
                    pair = frozenset([left.key, right.key])
                    if left.source == right.source or pair in seen or pair in forbidden or self.player_id(left.key) == self.player_id(right.key):
                        continue
                    seen.add(pair)
                    reasons = ['normalized_nickname_or_alias']
                    if left.club and right.club and normalize(left.club) == normalize(right.club):
                        reasons.append('same_club')
                    output.append(IdentityMatch(left=left.key, right=right.key, reasons=reasons))
        return output
