import json
import sqlite3

import httpx

from collector.remote_backfill import advance


def test_durable_media_queue_continues_batches_and_stops_when_empty(tmp_path):
    repo, state = tmp_path / 'repo', tmp_path / 'state'
    repo.mkdir(); state.mkdir()
    connection = sqlite3.connect(repo / 'florida.sqlite')
    connection.execute('CREATE TABLE game_crawl_queue (source TEXT,status TEXT,attempts INT,attempted_at TEXT)')
    connection.execute("INSERT INTO game_crawl_queue VALUES ('media_game','pending',0,NULL)")
    connection.commit()
    (state / 'media-backfill.json').write_text(json.dumps({'enabled': True, 'repository': 'test/florida'}), encoding='utf-8')
    requests = []
    run = {'id': 1, 'status': 'completed', 'conclusion': 'success', 'html_url': 'https://github.com/test/florida/actions/runs/1'}
    def handle(request):
        requests.append(request.method)
        if request.method == 'POST':
            assert json.loads(request.content)['inputs']['max_pages'] == '50'
            return httpx.Response(204)
        return httpx.Response(200, json={'workflow_runs': [run]})
    factory = lambda: httpx.Client(base_url='https://api.github.com', transport=httpx.MockTransport(handle))
    try:
        advance(repo, state, factory)
        assert requests == ['GET', 'POST']
        run['status'] = 'in_progress'
        advance(repo, state, factory)
        assert requests == ['GET', 'POST', 'GET']
        connection.execute("UPDATE game_crawl_queue SET status='done'"); connection.commit()
        run.update({'id': 2, 'status': 'completed'})
        advance(repo, state, factory)
        status = json.loads((state / 'media-backfill-status.json').read_text(encoding='utf-8'))
        assert status['state'] == 'complete' and requests.count('POST') == 1
    finally:
        connection.close()
