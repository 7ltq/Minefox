"""Compare document-cache limits in one isolated, warmed Gecko process tree."""
import argparse
import http.server
import json
import os
from pathlib import Path
import statistics
import subprocess
import tempfile
import threading
import time

from benchmark_gecko import memory_tree
from integration_gecko import Driver, available_port, require, wait_for


class HistoryFixture(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        body = b'''<!doctype html><meta charset="utf-8"><title>Local cache fixture</title>
        <h1>Local document-cache fixture</h1><script>
        window.retainedHeap = new Uint8Array(64 * 1024 * 1024);
        window.retainedHeap.fill(123);
        window.wasRestored = false;
        addEventListener('pageshow', event => { window.wasRestored = event.persisted; });
        </script>'''
        self.send_response(200)
        self.send_header('Content-Type', 'text/html; charset=utf-8')
        self.send_header('Content-Length', str(len(body)))
        self.send_header('Cache-Control', 'private, max-age=600')
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *_):
        pass


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--browser', type=Path, required=True)
    parser.add_argument('--driver', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    browser = args.browser.resolve(strict=True)
    args.output.mkdir(parents=True, exist_ok=True)
    run = Path(tempfile.mkdtemp(prefix='history-', dir=args.output)).resolve()
    profile = run / 'profile'; profile.mkdir()
    port = available_port()
    server = http.server.ThreadingHTTPServer(('127.0.0.1', 0), HistoryFixture)
    thread = threading.Thread(target=server.serve_forever, daemon=True); thread.start()
    environment = {**os.environ, 'XUL_APP_FILE': str(browser.parent / 'browser/minefox.ini'), 'MOZ_CRASHREPORTER_DISABLE': '1'}
    log = (run / 'driver.log').open('wb')
    process = subprocess.Popen([str(args.driver.resolve()), '--port', str(port), '--host', '127.0.0.1', '--allow-system-access'], env=environment, stdout=log, stderr=log)
    driver = Driver(f'http://127.0.0.1:{port}')
    report = {'run': str(run), 'browser': str(browser), 'headless': True,
              'metric': 'Windows process-tree private committed MiB, not resident RAM',
              'fixture': 'Eight sequential documents each retaining 64 MiB, cacheable HTTP headers',
              'order': [2, -1, 0, -1, 2], 'samples': []}
    try:
        def ready():
            try: return driver.command('GET', '/status', session=False, timeout=1)
            except Exception: return None
        wait_for('driver', ready)
        caps = driver.start(browser, profile)
        time.sleep(20)
        for sample, limit in enumerate(report['order']):
            driver.navigate('about:blank')
            with driver.chrome():
                driver.script('Services.prefs.setIntPref("browser.sessionhistory.max_total_viewers", arguments[0]);', limit)
                driver.script('const done=arguments[arguments.length-1];window.Minefox.reclaimMemory().then(done);', asynchronous=True)
            time.sleep(2)
            baseline = memory_tree(caps['moz:processID'])
            for page in range(8):
                driver.navigate(f'http://127.0.0.1:{server.server_port}/history?sample={sample}&page={page}')
                require(driver.script('return window.retainedHeap?.byteLength;') == 64*1024*1024, 'Fixture heap missing')
                time.sleep(0.3)
            # Collect discarded document heaps using about:memory's GC/CC commands.
            # Do not minimize: memory pressure would evict the live cache being measured.
            with driver.chrome():
                driver.script('Services.obs.notifyObservers(null,"child-gc-request"); Cu.forceGC(); Services.obs.notifyObservers(null,"child-cc-request"); Cu.forceCC();')
            time.sleep(3)
            loaded = memory_tree(caps['moz:processID'])
            driver.command('POST', '/back', {})
            restored = driver.script('return window.wasRestored;')
            require(restored is (limit != 0), f'Unexpected back/forward cache behavior at limit {limit}: {restored}')
            report['samples'].append({'limit': limit, 'baseline': baseline, 'loaded': loaded,
                                      'increment_private_mib': round(loaded['private_mib']-baseline['private_mib'], 2),
                                      'back_restored_from_cache': restored})
        report['median_increment_private_mib'] = {str(limit): statistics.median(s['increment_private_mib'] for s in report['samples'] if s['limit'] == limit) for limit in [2, -1, 0]}
        report['status'] = 'passed'
    finally:
        if driver.session: driver.stop_session()
        process.terminate(); process.wait(timeout=10); log.close()
        server.shutdown(); server.server_close(); thread.join(timeout=3)
    (args.output / 'history-benchmark.json').write_text(json.dumps(report, indent=2), encoding='utf-8')
    print(json.dumps(report))


if __name__ == '__main__':
    main()
