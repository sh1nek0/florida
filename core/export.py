from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import tempfile
import time
from collections import defaultdict
from pathlib import Path
from filelock import FileLock

from collector.schemas import Role, SourceId, now, stable_id
from core.database import Database
from core.deduplication import deduplicate, deduplicate_tournaments, eligible
from core.identity import IdentityResolver, canonical_profile_url, result_row_id
from core.period import SINCE, empty_activity, result_period
from core.rating import VERSION, recalculate
from core.statistics import calculate, empty_statistics

SOURCES = {
    'mafiauniverse': ('MafiaUniverse', 'https://mafiauniverse.org/', 'MU'),
    'media_game': ('Media Game', 'https://mediagame.by/', 'MG'),
    'go_mafia': ('Go Mafia', 'https://gomafia.pro/', 'GO'),
    'wakeup_mafia': ('Wake Up Mafia', 'http://wakeupmafia.ru/', 'WU'),
    'polemica': ('Polemica', 'https://polemicagame.com/', 'PO'),
}


def public_limitation(message):
    if 'curl 28' in message or 'Timeout' in message:
        return 'Источник не ответил на запрос до истечения времени ожидания.'
    if 'curl 35' in message:
        return 'Не удалось установить защищённое соединение с источником.'
    if 'Public HTTP failed' in message or 'Native public HTTP failed' in message:
        return 'Не удалось подключиться к публичному сайту. Нужна повторная проверка.'
    if 'Validation/parser failure' in message:
        return 'Данные не прошли проверку или структура страницы изменилась. Адаптер требует проверки.'
    return message


def write_json(path: Path, payload):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, separators=(',', ':'), allow_nan=False), encoding='utf-8')


def replace_file(temporary: Path, target: Path):
    # Windows file watchers and virus scanners can hold a short-lived read
    # handle. Keep the old complete file until an atomic replacement succeeds.
    for attempt in range(8):
        try:
            temporary.replace(target)
            return
        except PermissionError:
            if attempt == 7:
                raise
            time.sleep(min(.05 * 2 ** attempt, 1))


def export(database: Database, output: Path, mappings: Path, *, include_authenticated=False, identity_overlay=None):
    # One snapshot writer, including staging comparisons. This avoids rewriting
    # thousands of unchanged profiles on every background update.
    lock = FileLock(str(output.resolve()) + '.export.lock', timeout=60)
    with lock:
        return _export(database, output, mappings, include_authenticated=include_authenticated, export_lock=lock, identity_overlay=identity_overlay)


def _export(database, output, mappings, *, include_authenticated, export_lock, identity_overlay=None):
    resolver = IdentityResolver(mappings / 'identity.json', overlay=(identity_overlay or Path('.local/mappings/identity.json')) if include_authenticated else None)
    privacy_path = mappings / 'privacy.json'
    privacy = json.loads(privacy_path.read_text(encoding='utf-8')) if privacy_path.exists() else {}
    excluded_accounts = set(privacy.get('excluded_accounts', []))
    excluded_players = set(privacy.get('excluded_players', []))
    # Compute sports results on all accounts, then suppress publication. An opt-out
    # must not silently change every opponent's historical rating.
    with database.lock:
        accounts = database.records('accounts')
        resolver.bind_accounts(accounts)
        ratings = database.records('ratings')
        result_records = [r for r in database.records('game_results') if include_authenticated or r.visibility == 'public']
        games = deduplicate(database.records('games'), resolver, known_accounts={a.key for a in accounts})
        statistics = calculate(games)
        snapshots = recalculate(games)
        matches = resolver.candidates(accounts)
        database.persist_derived(games, statistics, snapshots, matches)
        source_tournaments = [t for t in database.records('tournaments') if include_authenticated or t.visibility == 'public']
        tournament_lookup = {(t.source, t.external_id): t for t in source_tournaments}
        tournaments = deduplicate_tournaments(source_tournaments)
        states = [json.loads(row['payload']) for row in database.connection.execute('SELECT payload FROM source_states')]
    published = [a for a in accounts if (include_authenticated or a.visibility == 'public') and a.key not in excluded_accounts and resolver.player_id(a.key) not in excluded_players]
    visible_keys = {a.key for a in published}
    groups = defaultdict(list)
    history = defaultdict(list)
    source_ratings = defaultdict(list)
    result_history = defaultdict(list)
    result_statistics = defaultdict(dict)
    activities = defaultdict(empty_activity)
    public_results = []
    for account in published:
        groups[resolver.player_id(account.key)].append(account)
    for rating in ratings:
        if rating.account_key in visible_keys:
            source_ratings[rating.account_key].append(rating.model_dump(mode='json'))
    for snapshot in snapshots:
        history[snapshot['player_id']].append(snapshot)
    for result in sorted(result_records, key=lambda r: (r.played_date.isoformat() if r.played_date else '', r.key), reverse=True):
        period = result_period(result, tournament_lookup)
        if period == 'outside':
            continue
        payload = result.model_dump(mode='json')
        payload['period_basis'] = period
        payload['id'] = stable_id('game_results', result.key)
        payload['participants'] = []
        associated = set()
        for row_index, participant in enumerate(result.participants):
            key = participant.account_key
            if key and (key in excluded_accounts or resolver.player_id(key) in excluded_players):
                continue
            row = participant.model_dump(mode='json')
            manual_player = resolver.rules.get('result_rows', {}).get(result_row_id(result, participant, row_index))
            if manual_player in excluded_players:
                continue
            row['player_id'] = resolver.player_id(key) if key in visible_keys else manual_player if manual_player in groups else None
            payload['participants'].append(row)
            if row['player_id']:
                associated.add(row['player_id'])
        public_results.append(payload)
        for player_id in associated:
            activity = activities[player_id]
            activity[period + '_records'] += 1
            activity['total_records'] += 1
            activity['status'] = 'observed' if activity['dated_records'] + activity['event_records'] else 'undated'
            rows = [p for p in payload['participants'] if p['player_id'] == player_id]
            # A profile shows its own result rows. Full lineups are exported
            # once in game shards rather than copied into every opponent file.
            result_history[player_id].append({**payload, 'participants': rows})
            stats = result_statistics[player_id].setdefault(result.source, {'source': result.source, 'records': 0, 'decided_games': 0, 'wins': 0, 'win_rate': None})
            stats['records'] += 1
            # Do not count an identity collision twice or guess an unknown role.
            if len(rows) == 1 and rows[0]['role'] and result.winner:
                stats['decided_games'] += 1
                stats['wins'] += Role(rows[0]['role']).team == result.winner
                stats['win_rate'] = 100 * stats['wins'] / stats['decided_games']

    output = output.resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    if output.exists() and any(output.iterdir()) and not (output / '.florida-export').exists():
        raise ValueError(f'Refusing to replace unmanaged directory: {output}')
    staging = Path(tempfile.mkdtemp(prefix='.florida-export-', dir=output.parent))
    (staging / '.florida-export').write_text('Managed by core.export', encoding='utf-8')
    relative_paths = {Path('.florida-export')}
    def stage_json(relative, payload):
        relative = Path(relative)
        relative_paths.add(relative)
        content = json.dumps(payload, ensure_ascii=False, separators=(',', ':'), allow_nan=False).encode('utf-8')
        target = output / relative
        if target.exists() and target.read_bytes() == content:
            return
        destination = staging / relative
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_bytes(content)
    players = []
    for player_id, linked in sorted(groups.items()):
        linked.sort(key=lambda account: account.key)
        aliases = sorted(set(name for a in linked for name in [a.nickname, *a.aliases]))
        pools = {}
        for pool in ('offline', 'online'):
            pool_history = [s for s in history[player_id] if s['pool'] == pool]
            pools[pool] = pool_history[-1] if pool_history else None
        latest_ratings = []
        for account in linked:
            by_system = {}
            for rating in sorted(source_ratings[account.key], key=lambda r: r['observed_at']):
                by_system[rating['system']] = rating
            latest_ratings.extend(by_system.values())
        item = {'id': player_id, 'nickname': resolver.display_name(player_id, linked[0].nickname), 'aliases': aliases, 'clubs': sorted({a.club for a in linked if a.club}), 'sources': sorted({a.source for a in linked}), 'fgr': pools, 'statistics': statistics.get(player_id, empty_statistics()), 'ratings': latest_ratings, 'activity': activities[player_id]}
        correction = privacy.get('corrections', {}).get(player_id, {})
        # Explicit allowlist prevents injecting private fields into public profiles.
        for field in ('nickname', 'aliases', 'clubs'):
            if field in correction:
                item[field] = correction[field]
        players.append(item)
        safe_games = []
        for game in games:
            participant = next((p for p in game.game.participants if p.account_key == player_id), None)
            if participant:
                safe_games.append({'id': game.id, 'played_at': game.game.played_at.isoformat(), 'tournament': game.game.tournament_name, 'role': participant.role, 'winner': game.game.winner, 'won': participant.role.team == game.game.winner, 'mode': game.game.mode, 'extra': participant.extra, 'extra_scale': participant.extra_scale, 'penalty': participant.penalty, 'mvp': participant.mvp, 'sources': game.sources, 'conflicts': game.conflicts})
        profile = {**item, 'accounts': [a.model_dump(mode='json') for a in linked], 'rating_history': history[player_id], 'original_rating_history': [r for a in linked for r in source_ratings[a.key]], 'games': safe_games, 'game_results': result_history[player_id], 'result_statistics': list(result_statistics[player_id].values())}
        known_urls = {canonical_profile_url(str(a.source_url)) for a in linked}
        profile['pending_profiles'] = [{'source_url': url, **value} for url, value in resolver.rules.get('links', {}).items() if value['player_id'] == player_id and url not in known_urls]
        stage_json(Path('players') / f'{player_id}.json', profile)
    shard_paths = []
    for index in range(0, len(players), 100):
        shard = players[index:index + 100]
        digest = hashlib.sha256(json.dumps(shard, sort_keys=True).encode()).hexdigest()[:12]
        path = f'rankings/{index // 100}-{digest}.json'
        stage_json(path, shard)
        shard_paths.append(path)
    tournament_paths = []
    for index in range(0, len(tournaments), 50):
        shard = tournaments[index:index + 50]
        digest = hashlib.sha256(json.dumps(shard, sort_keys=True).encode()).hexdigest()[:12]
        path = f'tournaments/{index // 50}-{digest}.json'
        stage_json(path, shard)
        tournament_paths.append(path)
    result_paths = []
    for index in range(0, len(public_results), 50):
        shard = public_results[index:index + 50]
        digest = hashlib.sha256(json.dumps(shard, sort_keys=True).encode()).hexdigest()[:12]
        path = f'game-results/{index // 50}-{digest}.json'
        stage_json(path, shard)
        result_paths.append(path)
    source_statuses = []
    for key, (name, url, short) in SOURCES.items():
        observations = [s for s in states if s['source'] == key]
        # A diagnostic games status must not overwrite the actual HTTP status
        # of the available public catalogue/ratings capability.
        data_checks = [s for s in observations if s['kind'] != 'games'] or observations
        latest = max(data_checks, key=lambda s: s['checked_at']) if data_checks else {}
        count = sum(a.source == key for a in published)
        status = latest.get('status', 'not_checked')
        if key == 'polemica':
            status = 'policy_blocked'
        source_statuses.append({'id': key, 'name': name, 'url': url, 'short': short, 'status': status, 'checked_at': latest.get('checked_at'), 'data_observed_at': max((a.observed_at.isoformat() for a in published if a.source == key), default=None), 'accounts': count, 'game_results': sum(r['source'] == key for r in public_results), 'coverage': latest.get('coverage', 'not_collected'), 'limitations': sorted({public_limitation(limitation) for s in observations for limitation in s['limitations']}) or (['Автоматический сбор запрещён соглашением; требуется разрешение.'] if key == 'polemica' else ['Сбор ещё не выполнен.'])})
    verified_games = sum(eligible(g.game) and not g.conflicts for g in games)
    manifest = {'schema_version': 2, 'generated_at': now().isoformat(), 'rating_version': VERSION, 'production_data': True, 'repository_url': None, 'summary': {'players': len(players), 'tournaments': len(tournaments), 'game_results': len(public_results), 'verified_games': verified_games if games else None, 'sources_with_data': sum(s['accounts'] > 0 or s['game_results'] > 0 for s in source_statuses)}, 'sources': source_statuses, 'ranking_shards': shard_paths, 'tournament_shards': tournament_paths, 'game_result_shards': result_paths, 'limitations': ['Результаты из источников доступны отдельно от проверенных игр FGR. Исходные рейтинги платформ несопоставимы напрямую.', 'Полнота последних 12 месяцев не подтверждена.', 'Онлайн и офлайн имеют отдельные пулы FGR.']}
    visible_player_ids = set(groups)
    manifest['player_redirects'] = {old: target for old, target in resolver.rules.get('redirects', {}).items() if old != target and target in visible_player_ids}
    manifest['collection_period'] = {'since': SINCE.isoformat(), 'until': now().date().isoformat(), 'coverage': 'partial', 'undated_results': sum(r['period_basis'] == 'undated' for r in public_results)}
    manifest['limitations'] = ['Результаты из источников доступны отдельно от проверенных игр FGR. Исходные рейтинги платформ несопоставимы напрямую.', 'Полнота истории с 1 января 2024 года не подтверждена.', 'Онлайн и офлайн имеют отдельные пулы FGR.']
    stage_json('manifest.json', manifest)
    # Replace files, manifest last. Directory renames fail on Windows while a
    # dev server watches public/data. Hashed shards keep manifest reads stable.
    with export_lock:
        output.mkdir(parents=True, exist_ok=True)
        files = [p for p in staging.rglob('*') if p.is_file()]
        try:
            for source in sorted(files, key=lambda p: p.name == 'manifest.json'):
                target = output / source.relative_to(staging)
                target.parent.mkdir(parents=True, exist_ok=True)
                temporary = target.with_name(target.name + '.tmp')
                shutil.copyfile(source, temporary)
                replace_file(temporary, target)
            for stale in output.rglob('*'):
                if stale.is_file() and stale.relative_to(output) not in relative_paths:
                    if not stale.resolve().is_relative_to(output):
                        raise ValueError('Unsafe export cleanup path')
                    stale.unlink()
        finally:
            if staging.resolve().parent != output.parent or not staging.name.startswith('.florida-export-'):
                raise ValueError('Unsafe staging cleanup path')
            shutil.rmtree(staging)
    return manifest


def main():
    parser = argparse.ArgumentParser(description='Export sanitized static JSON; no synthetic records')
    parser.add_argument('--db', type=Path, default=Path('.local/florida.sqlite'))
    parser.add_argument('--output', type=Path, default=Path('web/public/data'))
    parser.add_argument('--mappings', type=Path, default=Path('data/mappings'))
    parser.add_argument('--include-authenticated', action='store_true', help='Local preview only: include records obtained after manual login')
    args = parser.parse_args()
    database = Database(args.db)
    try:
        manifest = export(database, args.output, args.mappings, include_authenticated=args.include_authenticated)
        print(json.dumps(manifest['summary']))
    finally:
        database.close()


if __name__ == '__main__':
    main()
