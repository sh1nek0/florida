"""Continue authorized Media Game batches until its durable queue is drained."""
import json
import os
import sqlite3
import subprocess
from datetime import datetime, timedelta, timezone

import httpx


def github_client():
    environment = {**os.environ, 'GIT_TERMINAL_PROMPT': '0', 'GCM_INTERACTIVE': 'Never'}
    result = subprocess.run(['git', 'credential', 'fill'], input='protocol=https\nhost=github.com\n\n', text=True, capture_output=True, check=True, timeout=15, env=environment)
    credential = dict(line.split('=', 1) for line in result.stdout.splitlines() if '=' in line)
    return httpx.Client(base_url='https://api.github.com', timeout=30, headers={'Authorization': 'Bearer ' + credential['password'], 'Accept': 'application/vnd.github+json'})


def advance(repository, state, client_factory=github_client):
    config_path = state / 'media-backfill.json'
    if not config_path.exists():
        return
    config = json.loads(config_path.read_text(encoding='utf-8'))
    if not config.get('enabled'):
        return
    import re
    if not re.fullmatch(r'[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+', config['repository']):
        raise ValueError('Invalid configured code repository')
    connection = sqlite3.connect((repository / 'florida.sqlite').resolve().as_uri() + '?mode=ro', uri=True)
    try:
        counts = dict(connection.execute("SELECT status,COUNT(*) FROM game_crawl_queue WHERE source='media_game' GROUP BY status"))
        retry_rows = connection.execute("SELECT attempted_at FROM game_crawl_queue WHERE source='media_game' AND status='unavailable' AND attempts<3").fetchall()
    finally:
        connection.close()
    marker = state / 'media-backfill-status.json'
    status = json.loads(marker.read_text(encoding='utf-8')) if marker.exists() else {}
    def save():
        status.update({'updated_at': datetime.now(timezone.utc).isoformat(), 'queue': counts})
        temporary = marker.with_suffix('.tmp')
        temporary.write_text(json.dumps(status, ensure_ascii=False, indent=2), encoding='utf-8')
        temporary.replace(marker)
    if status.get('state') == 'needs_attention':
        return
    with client_factory() as client:
        path = f"/repos/{config['repository']}/actions/workflows/media-history.yml"
        response = client.get(path + '/runs', params={'event': 'workflow_dispatch', 'per_page': 1})
        response.raise_for_status()
        runs = response.json()['workflow_runs']
        run = runs[0] if runs else None
        if run and run['status'] != 'completed':
            status.update({'state': run['status'], 'run_id': run['id'], 'url': run['html_url']})
            save()
            return
        if run and status.get('finished_run') != run['id']:
            status['finished_run'] = run['id']
            signature = json.dumps(counts, sort_keys=True)
            status['stalled_batches'] = status.get('stalled_batches', 0) + 1 if signature == status.get('queue_signature') or run.get('conclusion') not in ('success', 'cancelled') else 0
            status['queue_signature'] = signature
        if status.get('stalled_batches', 0) >= 3:
            status['state'] = 'needs_attention'
            save()
            return
        remaining = counts.get('pending', 0) + counts.get('processing', 0)
        if not remaining and retry_rows:
            threshold = datetime.now(timezone.utc) - timedelta(minutes=10)
            if not any(row[0] and datetime.fromisoformat(row[0]) <= threshold for row in retry_rows):
                status['state'] = 'waiting_retry'
                save()
                return
            remaining = 1
        if not remaining and counts:
            status['state'] = 'partial_blocked' if any(counts.get(k) for k in ('auth_required', 'schema_changed', 'unavailable', 'robots_blocked')) else 'complete'
            save()
            return
        response = client.post(path + '/dispatches', json={'ref': 'main', 'inputs': {'since': config.get('since', '2024-01-01T00:00:00+03:00'), 'max_pages': '50'}})
        response.raise_for_status()
        status.update({'state': 'dispatched', 'batches_dispatched': status.get('batches_dispatched', 0) + 1})
        save()
