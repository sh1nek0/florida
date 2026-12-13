"""Manual source login in a separate Edge profile; session stays on this PC."""
from __future__ import annotations

import argparse
import asyncio
import ctypes
import json
import os
from pathlib import Path
from urllib.parse import urlsplit

from collector.schemas import now

LOGIN_PAGES = {'go_mafia': 'https://gomafia.pro/tournament/2701', 'mafiauniverse': 'https://mafiauniverse.org/Tournaments/GamesList/2470'}


class Blob(ctypes.Structure):
    _fields_ = [('size', ctypes.c_ulong), ('data', ctypes.POINTER(ctypes.c_ubyte))]


def protect(data: bytes, decrypt=False):
    if os.name != 'nt':
        raise RuntimeError('This local session helper requires Windows DPAPI')
    buffer = ctypes.create_string_buffer(data)
    original = Blob(len(data), ctypes.cast(buffer, ctypes.POINTER(ctypes.c_ubyte)))
    result = Blob()
    function = ctypes.windll.crypt32.CryptUnprotectData if decrypt else ctypes.windll.crypt32.CryptProtectData
    if not function(ctypes.byref(original), None, None, None, None, 1, ctypes.byref(result)):
        raise ctypes.WinError()
    try:
        return ctypes.string_at(result.data, result.size)
    finally:
        ctypes.windll.kernel32.LocalFree(result.data)


def session_cookies(path: Path, hostname: str):
    if not path.exists():
        return None
    data = json.loads(protect(path.read_bytes(), decrypt=True))
    if data['hostname'] != hostname:
        raise ValueError('Session origin differs from the configured source')
    import httpx
    jar = httpx.Cookies()
    for cookie in data['cookies']:
        domain = cookie['domain'].lstrip('.')
        if domain != hostname:
            continue
        jar.set(cookie['name'], cookie['value'], domain=cookie['domain'], path=cookie['path'])
    return jar


async def login(source, folder):
    from playwright.async_api import async_playwright
    folder.mkdir(parents=True, exist_ok=True)
    target = LOGIN_PAGES[source]
    hostname = urlsplit(target).hostname
    async with async_playwright() as playwright:
        context = await playwright.chromium.launch_persistent_context(str(folder / 'edge-profile'), channel='msedge', headless=False, no_viewport=True)
        page = context.pages[0] if context.pages else await context.new_page()
        baseline = await context.cookies(target)
        try:
            await page.goto(target, wait_until='domcontentloaded', timeout=30000)
        except Exception as error:
            # Keep the manual window open when the source connection is slow.
            print(f'Navigation did not finish: {type(error).__name__}. You can reload the page manually.', flush=True)
        (folder / 'status.json').write_text(json.dumps({'status': 'waiting_for_manual_login', 'opened_at': now().isoformat()}), encoding='utf-8')
        print('Manual login window opened. No credentials are entered by the collector.', flush=True)
        saved = None
        try:
            while context.pages:
                await asyncio.sleep(2)
                pages = [p for p in context.pages if urlsplit(p.url).hostname == hostname]
                cookies = await context.cookies(target)
                changed = cookies != baseline and any(not re_auth(p.url) for p in pages)
                requested = (folder / 'save-request').exists()
                if (changed or requested) and cookies != saved:
                    payload = {'hostname': hostname, 'saved_at': now().isoformat(), 'cookies': cookies}
                    (folder / 'session.dpapi').write_bytes(protect(json.dumps(payload).encode('utf-8')))
                    (folder / 'status.json').write_text(json.dumps({'status': 'session_saved', 'saved_at': now().isoformat(), 'cookie_count': len(cookies)}), encoding='utf-8')
                    saved = cookies
                    print('Session encrypted for the current Windows user. Browser can be closed.', flush=True)
                if requested:
                    (folder / 'save-request').unlink()
        except Exception as error:
            print(f'Browser session ended: {type(error).__name__}', flush=True)
        finally:
            await context.close()


def re_auth(url):
    return any(part in ('login', 'signin', 'auth') for part in urlsplit(url).path.lower().split('/'))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', choices=list(LOGIN_PAGES), default='go_mafia')
    args = parser.parse_args()
    asyncio.run(login(args.source, Path('.local/auth') / args.source))


if __name__ == '__main__':
    main()
