"""Exercise real identity UI/API with isolated anonymous data, never the user's DB."""
import json
import tempfile
from datetime import date
from pathlib import Path
from threading import Thread
from urllib.parse import urlsplit

from playwright.sync_api import expect, sync_playwright

from collector.schemas import Batch, PlayerAccount, ResultParticipant, SourceGameResult
from core.database import Database
from core.export import export
from core.identity import IdentityResolver
from core.local_server import EditorServer


def main():
    qa = Path('.local/qa').resolve()
    qa.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='identity-test-', dir=qa) as temporary:
        root = Path(temporary)
        maps, output, rules = root / 'maps', root / 'data', root / 'private' / 'identity.json'
        maps.mkdir(); (maps / 'identity.json').write_text('{}', encoding='utf-8')
        database = Database(root / 'db.sqlite')
        for i, (source, url) in enumerate((('mafiauniverse', 'https://mafiauniverse.org/Player/1'), ('media_game', 'https://mediagame.by/player/test-b'))):
            account = PlayerAccount(source=source, external_id=str(i), source_url=url, nickname='Test A' if i == 0 else 'Test B')
            result = SourceGameResult(source=source, external_id=f'test-game-{i}', source_url=url, played_date=date(2024, 1, 1), winner='red', participants=[ResultParticipant(seat=1, account_key=account.key, nickname=account.nickname, role='citizen', score=0)])
            database.ingest(Batch(source=source, accounts=[account], game_results=[result]), 'games', {'id': str(i)})
        export(database, output, maps)
        database.close()
        player_id = IdentityResolver().player_id('mafiauniverse:0')
        server = EditorServer(('127.0.0.1', 0), root / 'db.sqlite', maps, output, rules)
        thread = Thread(target=server.serve_forever, daemon=True); thread.start()
        errors = []
        try:
            with sync_playwright() as runtime:
                browser = runtime.chromium.launch(channel='msedge', headless=True)
                context = browser.new_context(viewport={'width': 1440, 'height': 1000})
                def data_route(route):
                    relative = urlsplit(route.request.url).path.split('/data/', 1)[1]
                    path = (output / relative).resolve()
                    if not path.is_relative_to(output.resolve()) or not path.is_file():
                        return route.fulfill(status=404, content_type='application/json', body='{}')
                    route.fulfill(status=200, content_type='application/json', body=path.read_bytes())
                def api_route(route):
                    path = urlsplit(route.request.url)
                    response = route.fetch(url=f'http://127.0.0.1:{server.server_port}' + path.path + ('?' + path.query if path.query else ''), headers={**route.request.headers, 'Host': '127.0.0.1:8765', 'Origin': 'http://127.0.0.1:5173'})
                    route.fulfill(response=response)
                context.route('**/data/**', data_route)
                context.route('**/__local/**', api_route)
                page = context.new_page(); page.on('pageerror', lambda error: errors.append(str(error)))
                page.goto(f'http://127.0.0.1:5173/#/player/{player_id}')
                page.get_by_role('button', name='Связать профили', exact=True).click()
                dialog = page.get_by_role('dialog')
                expect(dialog.get_by_role('heading', name='В одном профиле: 1')).to_be_visible()
                dialog.get_by_label('Найти профиль для объединения').fill('Test B')
                dialog.get_by_role('button', name='Добавить', exact=True).click()
                expect(dialog.get_by_role('heading', name='В одном профиле: 2')).to_be_visible()
                dialog.get_by_label('Общее имя игрока').fill('RF')
                button = dialog.get_by_role('button', name='Сохранить единый профиль', exact=True)
                expect(button).to_be_enabled(); button.click()
                expect(page.get_by_role('heading', name='RF', exact=True)).to_be_visible(timeout=20000)
                profile = json.loads((output / 'players' / f'{player_id}.json').read_text(encoding='utf-8'))
                assert len(profile['accounts']) == 2 and len(profile['game_results']) == 2
                page.get_by_role('button', name='Связать профили', exact=True).click()
                expect(page.get_by_role('heading', name='В одном профиле: 2')).to_be_visible()
                expect(page.locator('.identity-accounts .identity-account')).to_have_count(2)
                page.screenshot(path=str(qa / 'identity-desktop.png'), full_page=True)
                page.set_viewport_size({'width': 390, 'height': 844})
                assert page.evaluate('document.documentElement.scrollWidth <= document.documentElement.clientWidth')
                assert page.get_by_role('dialog').evaluate('(node) => node.scrollWidth <= node.clientWidth')
                page.screenshot(path=str(qa / 'identity-mobile.png'), full_page=True)
                page.get_by_role('button', name='Отвязать', exact=True).first.click()
                expect(page.get_by_role('dialog')).not_to_be_visible(timeout=20000)
                profile = json.loads((output / 'players' / f'{player_id}.json').read_text(encoding='utf-8'))
                assert len(profile['accounts']) == 1 and len(profile['game_results']) == 1
                browser.close()
        finally:
            server.shutdown(); server.server_close(); thread.join(timeout=3)
        assert not errors, errors
        print(json.dumps({'merge': 'passed', 'persistent_groups_and_games': 'passed', 'unlink': 'passed', 'mobile_overflow': False, 'page_errors': errors}))


if __name__ == '__main__':
    main()
