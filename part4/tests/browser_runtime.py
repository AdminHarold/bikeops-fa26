import os
from pathlib import Path
from playwright.sync_api import sync_playwright


def browser_options():
    if os.environ.get('P4_USE_BUNDLED_BROWSER') == '1':
        return {'headless': True}
    explicit = os.environ.get('BROWSER_EXECUTABLE')
    candidates = [Path('/Applications/Google Chrome.app/Contents/MacOS/Google Chrome'),
                  Path.home() / 'Applications/Google Chrome.app/Contents/MacOS/Google Chrome',
                  Path('/usr/bin/google-chrome'), Path('/usr/bin/chromium'), Path('/usr/bin/chromium-browser')]
    if explicit and not (Path(explicit).is_file() and os.access(explicit, os.X_OK)):
        raise ValueError('BROWSER_EXECUTABLE must point to an executable browser')
    path = explicit or next((str(p) for p in candidates if p.is_file() and os.access(p, os.X_OK)), None)
    return {'headless': True, **({'executable_path': path} if path else {})}


def smoke():
    with sync_playwright() as pw:
        browser = pw.chromium.launch(**browser_options())
        try:
            page = browser.new_page()
            page.set_content('<html><title>Local browser check</title><button>Check</button></html>')
            assert page.title() == 'Local browser check'
            page.get_by_role('button').click()
            assert page.evaluate('21*2') == 42
            assert page.screenshot().startswith(b'\x89PNG\r\n\x1a\n')
            print('Browser:', browser.version)
        finally:
            browser.close()
    print('PASS: browser smoke check')


if __name__ == '__main__':
    smoke()
