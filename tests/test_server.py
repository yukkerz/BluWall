"""End-to-end tests for server.py. Run: python tests/test_server.py"""
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.error
import urllib.request
from pathlib import Path

HERE = Path(__file__).parent
PASS = 'correct horse battery'
PORT = 8791
PIXEL = 'data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg=='


def call(method, path, body=None, token=None, raw=None):
    data = raw if raw is not None else (json.dumps(body).encode() if body is not None else None)
    req = urllib.request.Request(f'http://127.0.0.1:{PORT}{path}', data=data, method=method)
    if token:
        req.add_header('Authorization', 'Bearer ' + token)
    req.add_header('Content-Type', 'application/json')
    try:
        with urllib.request.urlopen(req, timeout=5) as r:
            ct = r.headers.get('Content-Type', '')
            b = r.read()
            return r.status, (json.loads(b) if 'json' in ct else b), r.headers
    except urllib.error.HTTPError as e:
        b = e.read()
        return e.code, (json.loads(b or b'{}') if 'json' in (e.headers.get('Content-Type') or '') else b), e.headers


def coll(title):
    return {'shelfItems': [{'id': 's1-1', 'title': title}], 'vinylItems': [], 'wishlistItems': []}


class Server(unittest.TestCase):
    home_network = '0'
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.web = web = Path(cls.tmp.name, 'web'); web.mkdir()
        (web / 'index.html').write_text('<!doctype html><title>BluWall Studio</title>', encoding='utf-8')
        cls.data = Path(cls.tmp.name, 'data')
        env = dict(os.environ, BLUWALL_PASSPHRASE=PASS, BLUWALL_DATA=str(cls.data), BLUWALL_WEB=str(web),
                   BLUWALL_PORT=str(PORT), BLUWALL_KEEP='5', BLUWALL_MAX_MB='0.01', BLUWALL_ART_MAX_MB='0.01', BLUWALL_SERVER_VERSION='srv-test')
        env['BLUWALL_HOME_NETWORK'] = cls.home_network
        cls.proc = subprocess.Popen([sys.executable, str(HERE.parent / 'server.py')], env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        for _ in range(60):
            try:
                if call('GET', '/api/health')[0] == 200:
                    break
            except Exception:
                time.sleep(0.1)
        s, b, _ = call('POST', '/api/pair', {'passphrase': PASS, 'device': 'PC'})
        assert s == 200, b
        cls.pc = b['token']
        cls.phone = call('POST', '/api/pair', {'passphrase': PASS, 'device': 'Phone'})[1]

    @classmethod
    def tearDownClass(cls):
        cls.proc.terminate(); cls.proc.wait(5); cls.tmp.cleanup()

    def test_01_app_public_with_revalidation(self):
        s, b, h = call('GET', '/')
        self.assertEqual(s, 200); self.assertIn(b'BluWall Studio', b)
        self.assertEqual(h['Cache-Control'], 'no-cache'); self.assertEqual(h['X-Content-Type-Options'], 'nosniff')
        self.assertEqual(call('GET', '/server.py')[0], 404)

    def test_02_health_and_app_version(self):
        s, b, _ = call('GET', '/api/health')
        self.assertEqual((s, b['ok'], b['auth'], b['server']), (200, True, True, 'srv-test'))
        self.assertIs(b.get('homeNetwork'), self.home_network == '1')
        before = b['appVersion']
        time.sleep(1.1)
        (self.web / 'index.html').write_text('<!doctype html><title>BluWall Studio v2</title>', encoding='utf-8')
        self.assertNotEqual(call('GET', '/api/health')[1]['appVersion'], before)  # open tabs will offer a reload

    def test_02c_assets(self):
        import gzip
        a = self.web / 'assets'; a.mkdir(exist_ok=True)
        (a / 'hd-still-s1-1.abc123.txt.gz').write_bytes(gzip.compress(b'data:image/webp;base64,AAAA', 9, mtime=0))
        # a gzip-capable client gets the compressed file as is; a plain client gets the decoded text
        req = urllib.request.Request(f'http://127.0.0.1:{PORT}/assets/hd-still-s1-1.abc123.txt', headers={'Accept-Encoding': 'gzip'})
        with urllib.request.urlopen(req, timeout=5) as r:
            self.assertEqual(r.headers.get('Content-Encoding'), 'gzip')
            self.assertIn('immutable', r.headers.get('Cache-Control'))
            self.assertEqual(gzip.decompress(r.read()), b'data:image/webp;base64,AAAA')
        req = urllib.request.Request(f'http://127.0.0.1:{PORT}/assets/hd-still-s1-1.abc123.txt', headers={'Accept-Encoding': 'identity'})
        with urllib.request.urlopen(req, timeout=5) as r:
            self.assertIsNone(r.headers.get('Content-Encoding'))
            self.assertEqual(r.read(), b'data:image/webp;base64,AAAA')
        # only the strict name pattern is served; missing, traversal and other files are 404
        for bad in ('/assets/missing.txt', '/assets/..%2Findex.txt', '/assets/a/b.txt', '/assets/hd-still-s1-1.abc123.txt.gz', '/assets/', '/assets/x.html'):
            self.assertEqual(call('GET', bad)[0], 404, bad)
        self.assertTrue(call('GET', '/api/health')[1].get('assets'))

    def test_02d_offline_helper_files(self):
        self.assertEqual(call('GET', '/sw.js')[0], 404)  # nothing deployed yet
        (self.web / 'sw.js').write_text('// sw', encoding='utf-8'); (self.web / 'manifest.webmanifest').write_text('{}', encoding='utf-8')
        s, b, h = call('GET', '/sw.js')
        self.assertEqual(s, 200); self.assertIn('javascript', h.get('Content-Type')); self.assertEqual(h.get('Service-Worker-Allowed'), '/'); self.assertEqual(h.get('Cache-Control'), 'no-cache')
        s, b, h = call('GET', '/manifest.webmanifest')
        self.assertEqual(s, 200); self.assertIn('manifest', h.get('Content-Type'))
        self.assertEqual(call('GET', '/sw.js/../server.py')[0], 404)
        self.assertEqual(call('GET', '/other.js')[0], 404)
        self.assertTrue(call('GET', '/api/health')[1].get('offline'))

    def test_02b_icons(self):
        for path in ('/favicon.ico', '/icon.png', '/apple-touch-icon.png'):
            s, b, h = call('GET', path)
            self.assertEqual((s, h['Content-Type']), (200, 'image/png')); self.assertTrue(b.startswith(b'\x89PNG'))

    def test_03_pairing(self):
        self.assertEqual(call('POST', '/api/pair', {'passphrase': 'wrong one entirely', 'device': 'X'})[0], 401)
        self.assertEqual(call('GET', '/api/collection')[0], 401)
        self.assertEqual(call('GET', '/api/collection', token=PASS)[0], 401)  # passphrase itself is not a device key
        self.assertEqual(call('GET', '/api/collection', token=self.pc)[0], 200)

    def test_04_collection_and_conflict(self):
        s, b, h = call('GET', '/api/collection', token=self.pc)
        self.assertEqual((b['version'], b['data']), (0, None)); self.assertEqual(h['Cache-Control'], 'no-store')
        s, b, _ = call('PUT', '/api/collection', {'baseVersion': 0, 'data': coll('A')}, token=self.pc)
        self.assertEqual((s, b['version']), (200, 1))
        s, b, _ = call('GET', '/api/collection', token=self.phone['token'])
        self.assertEqual((b['version'], b['device'], b['data']['shelfItems'][0]['title']), (1, 'PC', 'A'))
        call('PUT', '/api/collection', {'baseVersion': 1, 'data': coll('B')}, token=self.phone['token'])
        s, b, _ = call('PUT', '/api/collection', {'baseVersion': 1, 'data': coll('stale')}, token=self.pc)
        self.assertEqual(s, 409); self.assertEqual(b['current']['data']['shelfItems'][0]['title'], 'B')

    def test_05_versions_restore_and_limits(self):
        s, lst, _ = call('GET', '/api/versions', token=self.pc)
        self.assertEqual([v['version'] for v in lst][:2], [2, 1])
        s, b, _ = call('POST', '/api/restore/1', {}, token=self.pc)
        self.assertEqual((s, b['restoredFrom']), (200, 1))
        self.assertEqual(call('GET', '/api/collection', token=self.pc)[1]['data']['shelfItems'][0]['title'], 'A')
        big = {'baseVersion': 3, 'data': coll('x' * 20000)}
        self.assertEqual(call('PUT', '/api/collection', big, token=self.pc)[0], 413)
        self.assertEqual(call('PUT', '/api/collection', {'baseVersion': 3, 'data': {'nope': 1}}, token=self.pc)[0], 400)

    def test_06_artwork_sync(self):
        s, b, _ = call('PUT', '/api/art/s1-1:front', {'src': PIXEL, 'tint': '#112233'}, token=self.pc)
        self.assertEqual(s, 200); h = b['hash']
        s, idx, _ = call('GET', '/api/art', token=self.phone['token'])
        self.assertEqual(idx['items']['s1-1:front']['hash'], h)
        s, b, _ = call('GET', '/api/art/s1-1:front', token=self.phone['token'])
        self.assertEqual((b['src'], b['tint']), (PIXEL, '#112233'))
        self.assertEqual(call('PUT', '/api/art/s1-1:front', {'src': 'javascript:alert(1)', 'tint': '#112233'}, token=self.pc)[0], 400)
        self.assertEqual(call('PUT', '/api/art/../../etc:front', {'src': PIXEL, 'tint': '#112233'}, token=self.pc)[0], 404)
        self.assertEqual(call('DELETE', '/api/art/s1-1:front', token=self.pc)[0], 200)
        s, idx, _ = call('GET', '/api/art', token=self.pc)
        self.assertNotIn('s1-1:front', idx['items']); self.assertIn('s1-1:front', idx['deleted'])
        self.assertTrue(any((self.data / 'art' / '.trash').glob('s1-1__front--*.json')))  # old copy kept

    def test_07_devices_and_revoke(self):
        s, devs, _ = call('GET', '/api/devices', token=self.pc)
        names = {d['device']: d for d in devs}
        self.assertTrue(names['PC']['current']); self.assertFalse(names['Phone']['current'])
        self.assertNotIn('hash', names['PC'])
        self.assertEqual(call('DELETE', f"/api/devices/{self.phone['id']}", token=self.pc)[0], 200)
        self.assertEqual(call('GET', '/api/collection', token=self.phone['token'])[0], 401)
        self.assertEqual(call('GET', '/api/collection', token=self.pc)[0], 200)

    def test_07b_public_url(self):
        self.assertEqual(call('GET', '/api/health')[1]['publicUrl'], '')
        self.assertEqual(call('PUT', '/api/public-url', {'url': 'https://box.tail1.ts.net:8443'})[0], 401)
        self.assertEqual(call('PUT', '/api/public-url', {'url': 'http://evil.example'}, token=self.pc)[0], 400)
        self.assertEqual(call('PUT', '/api/public-url', {'url': 'https://box.tail1.ts.net:8443/'}, token=self.pc)[0], 200)
        self.assertEqual(call('GET', '/api/health')[1]['publicUrl'], 'https://box.tail1.ts.net:8443')

    def test_08_data_on_disk(self):
        self.assertTrue((self.data / 'collection.json').exists())
        devs = json.loads((self.data / 'devices.json').read_text())
        self.assertTrue(all('token' not in d and len(d['hash']) == 64 for d in devs))  # only hashes stored


if __name__ == '__main__':
    unittest.main(verbosity=2)
