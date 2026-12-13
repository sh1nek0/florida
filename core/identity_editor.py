"""Explicit, durable account grouping for the local Florida editor."""
from __future__ import annotations

import json
import hashlib
from pathlib import Path
from uuid import UUID, uuid4
from urllib.parse import urlsplit

from filelock import FileLock

from core.identity import IdentityResolver, canonical_profile_url, result_row_id
from collector.schemas import SourceGameResult
from core.period import result_period


class IdentityEditor:
    def __init__(self, database, path: Path, base: Path):
        self.database, self.path, self.base = database, path, base
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.lock = FileLock(str(path) + '.lock', timeout=60)

    def resolver(self):
        resolver = IdentityResolver(self.base, overlay=self.path)
        resolver.bind_accounts(self.accounts().values())
        return resolver

    def accounts(self):
        return {a.key: a for a in self.database.records('accounts')}

    def unlinked_rows(self, query='', source=None, wanted=None, target=None):
        resolver = self.resolver()
        output = []
        events = {(t.source, t.external_id): t for t in self.database.records('tournaments')}
        for record in self.database.connection.execute('SELECT payload FROM game_results' + (' WHERE source=?' if source else ''), (source,) if source else ()):
            raw = json.loads(record['payload'])
            if not any(not p.get('account_key') and (wanted or query.casefold() in (p.get('nickname') or '').casefold()) for p in raw['participants']):
                continue
            game = SourceGameResult.model_validate(raw)
            if result_period(game, events) == 'outside':
                continue
            for index, row in enumerate(game.participants):
                binding = result_row_id(game, row, index)
                if wanted and resolver.rules.get('result_rows', {}).get(binding) not in (None, target):
                    continue
                if row.account_key or (wanted and binding not in wanted) or (not wanted and (not query or query.casefold() not in (row.nickname or '').casefold() or binding in resolver.rules.get('result_rows', {}))):
                    continue
                output.append({'row_id': binding, 'source': game.source, 'nickname': row.nickname, 'source_url': str(game.source_url), 'tournament': game.tournament_name, 'date': str(game.played_date) if game.played_date else None, 'seat': row.seat})
        return output

    def revision(self):
        return hashlib.sha256(b'\0'.join(p.read_bytes() if p.exists() else b'' for p in (self.base, self.path))).hexdigest()

    def preview(self, target: str, keys: list[str], nickname: str | None = None):
        with self.lock:
            return self._preview(target, keys, nickname)

    def _preview(self, target: str, keys: list[str], nickname: str | None = None):
        UUID(target)
        known, resolver = self.accounts(), self.resolver()
        if not any(resolver.player_id(key) == target for key in known):
            raise ValueError('Игрок Florida не найден.')
        if not keys or len(keys) > 100 or any(key not in known for key in keys):
            raise ValueError('Выберите существующие профили из каталога.')
        groups = {target, *(resolver.player_id(key) for key in keys)}
        expanded = {key for key in known if resolver.player_id(key) in groups}
        if any(left in expanded and right in expanded for left, right in resolver.rules.get('never_merge', [])):
            raise ValueError('Для этих профилей сохранён запрет на объединение.')
        name = (nickname or resolver.display_name(target, next(a.nickname for k, a in known.items() if resolver.player_id(k) == target))).strip()
        if not name or len(name) > 120 or any(ord(c) < 32 for c in name):
            raise ValueError('Имя игрока должно содержать от 1 до 120 символов.')
        return {'player_id': target, 'nickname': name, 'revision': self.revision(), 'accounts': [{'key': key, 'source': known[key].source, 'nickname': known[key].nickname, 'source_url': str(known[key].source_url), 'player_id': resolver.player_id(key)} for key in sorted(expanded)]}

    def mutate(self, action: str, target: str, keys: list[str], nickname: str | None = None, expected_revision=None):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.lock:
            if expected_revision is not None and expected_revision != self.revision():
                raise ValueError('Связи изменились в другой вкладке. Закройте окно и откройте его снова.')
            # Re-read under the lock: two tabs must not overwrite each other's edits.
            resolver = self.resolver()
            rules = json.loads(self.path.read_text(encoding='utf-8')) if self.path.exists() else {}
            rules.setdefault('assignments', {})
            rules.setdefault('names', {})
            rules.setdefault('redirects', {})
            rules.setdefault('links', {})
            rules.setdefault('result_rows', {})
            if action == 'merge':
                result = self.preview(target, keys, nickname)
                for account in result['accounts']:
                    previous = account['player_id']
                    rules['assignments'][account['key']] = target
                    if previous != target:
                        rules['redirects'][previous] = target
                # Flatten historical redirects to keep bookmarked profile URLs valid.
                for previous, destination in list(rules['redirects'].items()):
                    if destination in {a['player_id'] for a in result['accounts']}:
                        rules['redirects'][previous] = target
                rules['names'][target] = result['nickname']
                for collection in ('links', 'result_rows'):
                    for key, value in resolver.rules.get(collection, {}).items():
                        previous = value['player_id'] if isinstance(value, dict) else value
                        if previous in {a['player_id'] for a in result['accounts']}:
                            rules[collection][key] = {**value, 'player_id': target} if isinstance(value, dict) else target
            elif action == 'unlink':
                if len(keys) != 1 or keys[0] not in self.accounts() or resolver.player_id(keys[0]) != target:
                    raise ValueError('Профиль не входит в выбранного игрока.')
                if sum(resolver.player_id(k) == target for k in self.accounts()) < 2:
                    raise ValueError('В группе остался один профиль.')
                new_id = str(uuid4())
                rules['assignments'][keys[0]] = new_id
                url = canonical_profile_url(str(self.accounts()[keys[0]].source_url))
                if rules['links'].get(url, {}).get('player_id') == target:
                    del rules['links'][url]
                result = {'player_id': target, 'detached_player_id': new_id}
            elif action in ('manual_link', 'remove_link', 'bind_rows', 'clear_rows'):
                UUID(target)
                if not any(resolver.player_id(k) == target for k in self.accounts()):
                    raise ValueError('Игрок Florida не найден.')
                if action == 'clear_rows':
                    rules['result_rows'] = {key: value for key, value in rules['result_rows'].items() if value != target}
                elif action == 'bind_rows':
                    if not keys or len(keys) > 100:
                        raise ValueError('Выберите от 1 до 100 строк игр.')
                    found = {row['row_id'] for row in self.unlinked_rows(wanted=set(keys), target=target)}
                    if set(keys) != found:
                        raise ValueError('Часть выбранных строк изменилась или уже связана с аккаунтом.')
                    for key in keys:
                        rules['result_rows'][key] = target
                else:
                    if len(keys) != 1:
                        raise ValueError('Укажите одну ссылку профиля.')
                    parsed = urlsplit(keys[0])
                    source = {'mafiauniverse.org': 'mafiauniverse', 'www.mafiauniverse.org': 'mafiauniverse', 'mediagame.by': 'media_game', 'gomafia.pro': 'go_mafia', 'wakeupmafia.ru': 'wakeup_mafia', 'polemicagame.com': 'polemica'}.get(parsed.hostname)
                    if not source or parsed.username is not None or parsed.password is not None or parsed.port is not None or parsed.scheme != ('http' if source == 'wakeup_mafia' else 'https') or not parsed.path.strip('/'):
                        raise ValueError('Нужна ссылка на профиль одной из пяти платформ.')
                    url = canonical_profile_url(keys[0])
                    if action == 'remove_link':
                        if rules['links'].get(url, {}).get('player_id') != target:
                            raise ValueError('Ссылка не входит в этот профиль.')
                        del rules['links'][url]
                    else:
                        if any(canonical_profile_url(str(a.source_url)) == url for a in self.accounts().values()):
                            raise ValueError('Профиль уже в каталоге. Найдите его по ссылке и добавьте к группе.')
                        if nickname:
                            key = next(k for k in self.accounts() if resolver.player_id(k) == target)
                            rules['names'][target] = self._preview(target, [key], nickname)['nickname']
                        rules['links'][url] = {'player_id': target, 'source': source, 'nickname': (nickname or '').strip()[:120], 'confirmed_by_user': True}
                result = {'player_id': target}
            else:
                raise ValueError('Неизвестное действие со связями.')
            # Validate the final state before replacing the previous complete file.
            IdentityResolver(rules={**resolver.rules, 'assignments': {**resolver.assignments, **rules['assignments']}})
            temporary = self.path.with_suffix('.tmp')
            temporary.write_text(json.dumps(rules, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
            temporary.replace(self.path)
            return result
