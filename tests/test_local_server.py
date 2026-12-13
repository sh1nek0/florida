import json
from threading import Thread

import httpx

from core.local_server import EditorServer
from core.database import Database


def test_loopback_writer_requires_host_origin_token_and_valid_json(tmp_path):
    database = Database(tmp_path / 'db.sqlite')
    database.close()
    server = EditorServer(('127.0.0.1', 0), tmp_path / 'db.sqlite', tmp_path / 'maps', tmp_path / 'output', tmp_path / 'private' / 'identity.json')
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        with httpx.Client(base_url=f'http://127.0.0.1:{server.server_port}', headers={'Host': '127.0.0.1:8765'}) as client:
            session = client.get('/__local/session')
            assert session.status_code == 200 and session.headers['cache-control'] == 'no-store'
            token = session.json()['token']
            assert client.get('/__local/session', headers={'Host': 'evil.invalid'}).status_code == 403
            assert client.get('/__local/session', headers={'Origin': 'https://evil.invalid'}).status_code == 403
            assert client.post('/__local/identity', json={}).status_code == 403
            assert client.post('/__local/identity', json={}, headers={'Origin': 'http://127.0.0.1:5173', 'X-Florida-Token': 'wrong'}).status_code == 403
            response = client.post('/__local/identity', content='not-json', headers={'Origin': 'http://127.0.0.1:5173', 'X-Florida-Token': token, 'Content-Type': 'application/json'})
            assert response.status_code == 400
            assert not (tmp_path / 'private' / 'identity.json').exists()
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=3)
