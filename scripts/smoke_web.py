"""Local UI verification. Requires optional Playwright and existing Microsoft Edge.

Run against a local Florida preview only; never use this to bypass source limits.
Screenshots are saved in ignored .local/qa/.
"""
import argparse
import json
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import expect, sync_playwright


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--url', default='http://127.0.0.1:5173/')
    args = parser.parse_args()
    if urlsplit(args.url).hostname not in ('127.0.0.1', 'localhost'):
        raise ValueError('Local preview only')
    folder = Path('.local/qa')
    folder.mkdir(parents=True, exist_ok=True)
    errors = []
    checks = []
    with sync_playwright() as runtime:
        browser = runtime.chromium.launch(channel='msedge', headless=True)
        page = browser.new_page(viewport={'width': 1440, 'height': 1000}, device_scale_factor=1)
        page.set_default_timeout(15000)
        page.on('pageerror', lambda error: errors.append(str(error)))
        page.goto(args.url, wait_until='networkidle')
        expect(page.get_by_role('heading', name='Игроки на радаре')).to_be_visible()
        expect(page.locator('.source-card')).to_have_count(5)
        assert page.evaluate('document.documentElement.scrollWidth <= window.innerWidth')
        page.screenshot(path=str(folder / 'home-desktop.png'), full_page=True)
        checks.append('home, five sources, no desktop horizontal overflow')
        if page.locator('.players-table tbody tr').count():
            nickname = page.locator('.player-name strong').first.inner_text()
            page.get_by_role('textbox', name='Найти игрока', exact=True).fill(nickname)
            page.get_by_role('button', name='Найти игрока', exact=True).click()
            expect(page).to_have_url(args.url + '#/rating')
            expect(page.locator('.player-name strong').first).to_have_text(nickname)
            page.get_by_role('button', name='Очистить поиск').click()
            page.locator('.compare-add').nth(0).click()
            page.locator('.compare-add').nth(1).click()
            page.get_by_role('link', name='Сравнить игроков', exact=True).click()
            expect(page.locator('.comparison-card')).to_have_count(2)
            expect(page.get_by_role('heading', name='Для сравнения нужны игровые протоколы')).to_be_visible()
            page.screenshot(path=str(folder / 'comparison-desktop.png'), full_page=True)
            page.locator('.comparison-card a').first.click()
            expect(page.get_by_role('heading', name='Аккаунты и исходные рейтинги')).to_be_visible()
            expect(page.locator('.account-card')).to_have_count(1)
            expect(page.get_by_role('heading', name='История пока недоступна')).to_be_visible()
            page.screenshot(path=str(folder / 'profile-desktop.png'), full_page=True)
            checks.append('search, clear, select two, comparison, profile, honest missing data')
        page.get_by_role('link', name='Игроки и рейтинг', exact=True).click()
        page.get_by_role('button', name='Рейтинг FGR', exact=True).click()
        expect(page.get_by_role('heading', name='Рейтинг начинается с проверенных игр')).to_be_visible()
        page.get_by_label('Пул рейтинга').select_option('online')
        expect(page.get_by_role('heading', name='Рейтинг начинается с проверенных игр')).to_be_visible()
        checks.append('separate empty FGR pools, no invented 1500 ratings')
        page.get_by_role('link', name='Турниры', exact=True).click()
        if page.locator('.tournament-card').count():
            assert page.locator('.tournament-card').first.get_attribute('href').startswith('https://')
        page.get_by_role('link', name='Методология', exact=True).click()
        expect(page.get_by_role('heading', name='Статус пяти платформ')).to_be_visible()
        expect(page.locator('.source-detail')).to_have_count(5)
        checks.append('tournaments, provenance links, source methodology')
        mobile = browser.new_page(viewport={'width': 390, 'height': 844}, is_mobile=True, has_touch=True, device_scale_factor=1)
        mobile.on('pageerror', lambda error: errors.append(str(error)))
        mobile.goto(args.url, wait_until='networkidle')
        expect(mobile.get_by_role('heading', name='Игроки на радаре')).to_be_visible()
        assert mobile.evaluate('document.documentElement.scrollWidth <= document.documentElement.clientWidth')
        assert mobile.evaluate('window.innerWidth <= 390')
        mobile.screenshot(path=str(folder / 'home-mobile.png'), full_page=True)
        mobile.get_by_role('button', name='Открыть меню').click()
        mobile.get_by_role('link', name='Игроки и рейтинг', exact=True).click()
        expect(mobile.get_by_role('textbox', name='Поиск в каталоге')).to_be_visible()
        assert mobile.evaluate('document.documentElement.scrollWidth <= document.documentElement.clientWidth')
        mobile.screenshot(path=str(folder / 'rating-mobile.png'), full_page=True)
        checks.append('390px mobile layout, menu, catalogue, contained table overflow')
        browser.close()
    if errors:
        raise AssertionError(errors)
    report = {'checks': checks, 'page_errors': errors}
    (folder / 'report.json').write_text(json.dumps(report, indent=2), encoding='utf-8')
    print(json.dumps(report))


if __name__ == '__main__':
    main()
