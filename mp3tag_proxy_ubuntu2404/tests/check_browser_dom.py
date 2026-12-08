"""Optional Chromium DOM smoke check (requires Playwright + Chromium, not at runtime)."""
from pathlib import Path
import sys
from playwright.sync_api import sync_playwright
from test_extra import ts, TS_INDEX, TS_RELEASE_INDEX, TS_TRACK, TS_RELEASE
from test_traxsource_import import TRACK_SEARCH, RELEASE_SEARCH, TRACK_URL, RELEASE_URL

root = Path(__file__).resolve().parents[1]
capture = (root/'firefox-addon/capture.js').read_text()
# Inject a fixture URL in the browser DOM test only; do not navigate to external sites.
capture = capture.replace('function capturePage()', 'function capturePage(fixtureUrl)').replace('new URL(location.href)', 'new URL(fixtureUrl)')
with sync_playwright() as p:
    browser = p.chromium.launch(executable_path='/usr/bin/chromium', headless=True, args=['--no-sandbox'])
    page = browser.new_page()
    cases = [
        (TRACK_SEARCH, TS_INDEX, 'results', lambda d: d['results'][0]['title']=='A & B (Extended Mix)'),
        (RELEASE_SEARCH, TS_RELEASE_INDEX, 'results', lambda d: d['results'][0]['album']=='Release'),
        (TRACK_URL+'/a-b', TS_TRACK, 'bpm', lambda d: d['bpm']=='126' and d['title_id']=='456' and d['cover'].endswith('/cover.jpg')),
        (RELEASE_URL+'/release', TS_RELEASE, 'catalog', lambda d: d['catalog']=='CAT001' and d['albumartist']=='Artist 1'),
        (TRACK_URL+'/a-b', TS_TRACK.replace('<div class="ttl-info ellip">Release: <a href="/title/456/release" title="Release">Release</a></div>', '<div data-cart=\'{"title_id":456,"track_id":123,"cookie":"secret_fixture_cart"}\'></div>'), 'title_id', lambda d: d['title_id']=='456'),
    ]
    # Use synthetic DOM and abort all resource requests. No real Traxsource navigation.
    page.route('**/*', lambda route: route.abort())
    for url, html, key, check in cases:
        augmented=html.replace('</html>', '<form><input name="password" value="secret_fixture_form"></form><script type="application/json">"secret_fixture_script"</script><div>secret_fixture_account</div></html>')
        page.set_content(augmented, wait_until='domcontentloaded')
        payload=page.evaluate('(' + capture + ')', url)
        assert not any(secret in payload['html'] for secret in ['secret_fixture_form','secret_fixture_script','secret_fixture_account','secret_fixture_cart']), payload
        result=ts.parse_snapshot(payload['url'], payload['html'])
        assert check(result), result
        print('PASS DOM extraction:', url, key)
    for url, html in [(TRACK_SEARCH,'<title>Just a moment...</title>'),('https://example.com/track/123',TS_TRACK),('https://www.traxsource.com/account',TS_TRACK)]:
        page.set_content(html, wait_until='domcontentloaded')
        try: page.evaluate('(' + capture + ')', url)
        except Exception: print('PASS DOM rejection:', url)
        else: raise AssertionError('Invalid page accepted: '+url)
    browser.close()
