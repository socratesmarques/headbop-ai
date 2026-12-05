"""Real local operator login and responsive analytics; email is captured only here."""
import os
import re
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import time

import httpx
from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]


def main():
    results = ROOT / 'test-results' / 'analytics'
    results.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='headbop-analytics-') as folder:
        directory = Path(folder)
        with socket.socket() as sock:
            sock.bind(('127.0.0.1', 0))
            port = sock.getsockname()[1]
        base = f'http://127.0.0.1:{port}'
        worker = directory / 'server.py'
        code_path = directory / 'test-code'
        worker.write_text('''import os
import re
from pathlib import Path
import uvicorn
from headbop.main import app

def capture(email, code):
    Path(os.environ['TEST_CODE_FILE']).write_text(code)
    return True

app.state.commerce.send_code = capture
uvicorn.run(app, host='127.0.0.1', port=int(os.environ['TEST_PORT']), proxy_headers=False)
''')
        env = {**os.environ, 'PYTHONPATH': str(ROOT), 'HEADBOP_ENV': 'development',
               'HEADBOP_COMMERCE': '1', 'HEADBOP_ANALYTICS_ENABLED': '1',
               'HEADBOP_ADMIN_EMAIL': 'operator@example.com', 'HEADBOP_PUBLIC_ORIGIN': base,
               'HEADBOP_DATA_DIR': str(directory / 'data'), 'SUPABASE_DB_URL': '',
               'CAKTO_ENABLED': '0', 'HEADBOP_COMMERCE_PREFLIGHT': '0',
               'TEST_CODE_FILE': str(code_path), 'TEST_PORT': str(port)}
        with (results / 'server.log').open('w') as log:
            server = subprocess.Popen([sys.executable, str(worker)], env=env, stdout=log, stderr=log)
            try:
                for _ in range(80):
                    try:
                        if httpx.get(base + '/api/health').status_code == 200:
                            break
                    except httpx.HTTPError:
                        pass
                    time.sleep(.25)
                with sync_playwright() as p:
                    browser = p.chromium.launch(executable_path=os.getenv('HEADBOP_BROWSER_EXECUTABLE', '/usr/bin/chromium'), args=['--no-sandbox'])
                    context = browser.new_context(viewport={'width':1440,'height':1000})
                    page = context.new_page()
                    errors = []
                    page.on('pageerror', lambda error: errors.append(str(error)))
                    with page.expect_response('**/api/analytics/event') as collected:
                        page.goto(base)
                    assert collected.value.status == 204
                    page.goto(base+'/admin')
                    expect(page.locator('#login')).to_be_visible()
                    expect(page.locator('#dashboard')).to_be_hidden()
                    page.route('**/api/admin/request-code', lambda route: route.fulfill(status=429, headers={'Retry-After':'125'}, json={'code':'rate_limited'}))
                    page.locator('#send').click()
                    expect(page.locator('#send')).to_be_disabled()
                    expect(page.locator('#send')).to_have_text(re.compile(r'Reenviar em 2:'))
                    page.unroute('**/api/admin/request-code')
                    page.reload()
                    expect(page.locator('#send')).to_be_enabled()
                    page.locator('#send').click()
                    expect(page.locator('#verify')).to_be_visible()
                    expect(page.locator('#code')).to_be_focused()
                    page.reload()
                    expect(page.locator('#verify')).to_be_visible()
                    page.locator('#code').fill(code_path.read_text())
                    page.locator('#code').press('Enter')
                    expect(page.locator('#dashboard')).to_be_visible()
                    expect(page.locator('#cards')).to_contain_text('Visitas')
                    expect(page.locator('#daily')).not_to_contain_text('Ainda não')
                    for width in [320,390,768,1440]:
                        page.set_viewport_size({'width':width,'height':1000})
                        assert page.evaluate('document.documentElement.scrollWidth <= innerWidth'), width
                        page.screenshot(path=str(results / f'dashboard-{width}.png'), full_page=True)
                    page.locator('#period').select_option('30')
                    expect(page.locator('#dashboard')).to_be_visible()
                    page.locator('#logout').click()
                    expect(page.locator('#login')).to_be_visible()
                    expect(page.locator('#dashboard')).to_be_hidden()
                    # Opt-out suppresses subsequent visit collection, including reload.
                    page.goto(base+'/privacy')
                    page.locator('#analytics-optout').click()
                    events=[]
                    page.on('request', lambda req: events.append(req.url) if '/api/analytics/event' in req.url else None)
                    page.goto(base)
                    page.wait_for_load_state('networkidle')
                    assert not events, events
                    assert not errors, errors
                    browser.close()
                print('PASS: first-party visits, protected dashboard, email-code login, logout, opt-out and 320/390/768/1440px; no JS errors')
            finally:
                server.terminate()
                server.wait(timeout=15)


if __name__ == '__main__':
    main()
