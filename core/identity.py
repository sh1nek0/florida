import json
from collections import defaultdict
from pathlib import Path
from uuid import UUID

from collector.schemas import IdentityMatch, PlayerAccount, stable_id
from core.normalization import normalize


class IdentityResolver:
    def __init__(self, path: Path | None = None, rules: dict | None = None):
        self.rules = rules if rules is not None else (json.loads(path.read_text(encoding='utf-8')) if path and path.exists() else {})
        self.assignments = self.rules.get('assignments', {})
        for value in self.assignments.values():
            UUID(value)
        for left, right in self.rules.get('never_merge', []):
            if self.player_id(left) == self.player_id(right):
                raise ValueError(f'Identity assignment violates never_merge: {left}, {right}')

    def player_id(self, account_key: str) -> str:
        return self.assignments.get(account_key, stable_id('player', account_key))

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
