"""Loopback-only editor. The public static site has no write endpoint."""
from __future__ import annotations

import argparse
import json
import secrets
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Lock, Thread
from urllib.parse import parse_qs, urlsplit

from core.database import Database
from core.export import export
from core.identity_editor import IdentityEditor

HOSTS = {'127.0.0.1:8765', 'localhost:8765', '127.0.0.1:5173', 'localhost:5173'}
ORIGINS = {'http://' + host for host in HOSTS}


class EditorServer(ThreadingHTTPServer):
    def __init__(self, address, db, mappings, output, local_rules):
        super().__init__(address, Handler)
        self.db_path, self.mappings, self.output, self.local_rules = db, mappings, output, local_rules
        self.token, self.update_lock = secrets.token_urlsafe(32), Lock()
        self.export_status = {'state': 'idle'}

    def start_export(self, player_id):
        self.export_status = {'state': 'running', 'player_id': player_id}
        def work():
            db = Database(self.db_path)
            try:
                export(db, self.output, self.mappings, include_authenticated=True, identity_overlay=self.local_rules)
                self.export_status = {'state': 'done', 'player_id': player_id}
            except Exception as error:
                self.export_status = {'state': 'error', 'message': type(error).__name__, 'player_id': player_id}
            finally:
                db.close()
                self.update_lock.release()
        Thread(target=work, daemon=True).start()


class Handler(BaseHTTPRequestHandler):
    def setup(self):
        super().setup()
        self.connection.settimeout(15)
    def log_message(self, *_):
        pass  # No search terms, profile URLs or session tokens in logs.

    def respond(self, status, value):
        body = json.dumps(value, ensure_ascii=False).encode('utf-8')
        self.send_response(status)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Cache-Control', 'no-store')
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def permitted(self, write=False):
        origin = self.headers.get('Origin')
        valid = self.headers.get('Host') in HOSTS and (origin is None or origin in ORIGINS)
        if write:
            valid = valid and origin in ORIGINS and secrets.compare_digest(self.headers.get('X-Florida-Token', ''), self.server.token)
        if not valid:
            self.respond(403, {'error': 'Доступ к локальному редактору запрещён.'})
        return valid

    def do_GET(self):
        if not self.permitted():
            return
        parsed = urlsplit(self.path)
        if parsed.path == '/__local/session':
            return self.respond(200, {'token': self.server.token, 'editing': True})
        if parsed.path == '/__local/status':
            return self.respond(200, self.server.export_status)
        if parsed.path not in ('/__local/accounts', '/__local/unlinked', '/__local/bound'):
            return self.respond(404, {'error': 'Неизвестный адрес.'})
        query = parse_qs(parsed.query).get('q', [''])[0].casefold().strip()[:250]
        db = Database(self.server.db_path)
        try:
            editor = IdentityEditor(db, self.server.local_rules, self.server.mappings / 'identity.json')
            if parsed.path == '/__local/bound':
                target = parse_qs(parsed.query).get('player_id', [''])[0]
                return self.respond(200, {'count': sum(value == target for value in editor.resolver().rules.get('result_rows', {}).values())})
            if parsed.path == '/__local/unlinked':
                rows = editor.unlinked_rows(query) if len(query) >= 2 else []
                return self.respond(200, {'rows': rows[:100], 'total': len(rows)})
            resolver = editor.resolver()
            rows = [{'key': key, 'source': a.source, 'nickname': a.nickname, 'source_url': str(a.source_url), 'player_id': resolver.player_id(key)} for key, a in editor.accounts().items() if query and query in (a.nickname + ' ' + resolver.display_name(resolver.player_id(key), a.nickname) + ' ' + str(a.source_url) + ' ' + key).casefold()]
            rows.sort(key=lambda r: (r['nickname'].casefold() != query, r['nickname'].casefold(), r['key']))
            self.respond(200, {'accounts': rows[:40], 'total': len(rows)})
        finally:
            db.close()

    def do_POST(self):
        if not self.permitted(write=True):
            return
        if self.path not in ('/__local/preview', '/__local/identity'):
            return self.respond(404, {'error': 'Неизвестный адрес.'})
        db = None
        acquired = False
        try:
            length = int(self.headers.get('Content-Length', '0'))
            if not 0 < length <= 32000 or self.headers.get_content_type() != 'application/json' or self.headers.get('Transfer-Encoding'):
                raise ValueError('Ожидается небольшой JSON-запрос.')
            body = json.loads(self.rfile.read(length))
            target, keys = body['player_id'], body['account_keys']
            if not isinstance(keys, list) or not all(isinstance(k, str) for k in keys):
                raise ValueError('Некорректный список профилей.')
            db = Database(self.server.db_path)
            editor = IdentityEditor(db, self.server.local_rules, self.server.mappings / 'identity.json')
            if self.path == '/__local/preview':
                return self.respond(200, editor.preview(target, keys, body.get('nickname')))
            acquired = self.server.update_lock.acquire(blocking=False)
            if not acquired:
                return self.respond(409, {'error': 'Предыдущая связь ещё сохраняется. Дождитесь обновления.'})
            if not isinstance(body.get('revision'), str):
                raise ValueError('Сначала проверьте список профилей в окне связывания.')
            result = editor.mutate(body.get('action', 'merge'), target, keys, body.get('nickname'), expected_revision=body['revision'])
            self.server.start_export(result['player_id'])
            acquired = False  # Export worker now owns the lock.
            self.respond(202, result)
        except (ValueError, KeyError, TypeError) as error:
            self.respond(400, {'error': str(error)})
        except Exception:
            self.respond(500, {'error': 'Не удалось сохранить связь. Предыдущие данные сохранены.'})
        finally:
            if acquired:
                self.server.update_lock.release()
            if db:
                db.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--db', type=Path, default=Path('.local/florida.sqlite'))
    parser.add_argument('--mappings', type=Path, default=Path('data/mappings'))
    parser.add_argument('--output', type=Path, default=Path('web/public/data'))
    args = parser.parse_args()
    server = EditorServer(('127.0.0.1', 8765), args.db, args.mappings, args.output, Path('.local/mappings/identity.json'))
    try:
        server.serve_forever()
    finally:
        server.server_close()


if __name__ == '__main__':
    main()
