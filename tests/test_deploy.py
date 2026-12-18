"""Tests for deploy_app.py (publish / rollback on the bluwall-app share). Run: python tests/test_deploy.py"""
import os
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path

HERE = Path(__file__).parent
DEPLOY = HERE.parent / 'deploy_app.py'


class Deploy(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.share = self.root / 'share'
        self.share.mkdir()

    def tearDown(self):
        self.tmp.cleanup()

    def app(self, name):
        p = self.root / f'{name}.html'
        p.write_text(f'<!doctype html><html><title>BluWall Studio</title><body>version {name}</body></html>', encoding='utf-8')
        return p

    def run_deploy(self, *args, ok=True):
        r = subprocess.run([sys.executable, str(DEPLOY), '--share', str(self.share), *args], capture_output=True, text=True)
        if ok:
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        return r

    def live(self):
        return (self.share / 'index.html').read_text(encoding='utf-8').split('version ')[1].split('<')[0]

    def publish(self, name):
        self.run_deploy('--app', str(self.app(name)))
        self.assertEqual(self.live(), name)

    def test_publish_rollback_publish_rollback(self):
        """Regression: A,B,C -> rollback (B) -> D -> rollback must give B, never the undone C."""
        for v in 'ABC':
            self.publish(v)
        self.run_deploy('--rollback'); self.assertEqual(self.live(), 'B')
        self.publish('D')
        self.run_deploy('--rollback'); self.assertEqual(self.live(), 'B')
        self.run_deploy('--rollback'); self.assertEqual(self.live(), 'A')
        r = self.run_deploy('--rollback', ok=False)
        self.assertNotEqual(r.returncode, 0); self.assertEqual(self.live(), 'A')
        undone = sorted((self.share / 'old-versions' / 'rolled-back').glob('undone-*.html'))
        self.assertEqual([p.read_text().split('version ')[1].split('<')[0] for p in undone], ['C', 'D', 'B'])  # kept, but never restored

    def test_same_version_is_a_no_op(self):
        self.publish('A')
        r = self.run_deploy('--app', str(self.root / 'A.html'))
        self.assertIn('already has this exact version', r.stdout)
        self.assertEqual(list((self.share / 'old-versions').glob('index-*.html')), [])

    def test_refuses_non_bluwall_file(self):
        bad = self.root / 'bad.html'; bad.write_text('<html>something else</html>')
        r = self.run_deploy('--app', str(bad), ok=False)
        self.assertNotEqual(r.returncode, 0); self.assertFalse((self.share / 'index.html').exists())

    def test_keeps_last_ten(self):
        for i in range(13):
            self.publish(f'v{i}')
        self.assertEqual(len(list((self.share / 'old-versions').glob('index-*.html'))), 10)

    def test_lean_publish_and_rollback(self):
        import gzip
        def lean_app(tag, art):
            p = self.root / f'lean-{tag}.html'
            p.write_text('<!doctype html><html><title>BluWall Studio</title><body>version %s'
                         '<script type="application/octet-stream" id="hd-still-s1-1" data-name="X">%s</script>'
                         '<script id="sb-db" type="application/json">{"rows":[1]}</script>'
                         '<script id="code">var a=1;</script></body></html>' % (tag, art), encoding='utf-8')
            return p
        self.publish('FULL0')
        self.run_deploy('--lean', '--app', str(lean_app('L1', 'data:image/webp;base64,AAAA')))
        idx = (self.share / 'index.html').read_text(encoding='utf-8')
        self.assertIn('data-lazy="hd-still-s1-1.', idx); self.assertNotIn('AAAA', idx)
        files = sorted((self.share / 'assets').glob('*.txt.gz'))
        self.assertEqual(len(files), 2)
        self.assertEqual({gzip.decompress(f.read_bytes()).decode() for f in files}, {'data:image/webp;base64,AAAA', '{"rows":[1]}'})
        # unchanged assets are not copied again; a changed picture adds one new file and keeps the old one
        self.run_deploy('--lean', '--app', str(lean_app('L2', 'data:image/webp;base64,BBBB')))
        self.assertEqual(len(list((self.share / 'assets').glob('*.txt.gz'))), 3)
        self.run_deploy('--rollback')  # back to L1: its picture file is still there
        self.assertIn('version L1', (self.share / 'index.html').read_text(encoding='utf-8'))
        name = __import__('re').search(r'data-lazy="([^"]+)"', (self.share / 'index.html').read_text(encoding='utf-8')).group(1)
        self.assertTrue((self.share / 'assets' / f'{name}.txt.gz').exists())

    def test_lean_replaces_same_size_wrong_content(self):
        import gzip, re
        self.publish('FULL0')
        app = self.root / 'lean-x.html'
        app.write_text('<!doctype html><html><title>BluWall Studio</title><body>version X'
                       '<script type="application/octet-stream" id="hd-still-s1-1" data-name="X">data:image/webp;base64,AAAA</script></body></html>', encoding='utf-8')
        self.run_deploy('--lean', '--app', str(app))
        idx = (self.share / 'index.html').read_text(encoding='utf-8')
        name = re.search(r'data-lazy="([^"]+)"', idx).group(1)
        f = self.share / 'assets' / f'{name}.txt.gz'
        good = f.read_bytes()
        f.write_bytes(b'x' * len(good))  # same size, wrong content (a damaged or stale file)
        app.write_text(app.read_text(encoding='utf-8') + ' ', encoding='utf-8')  # new page so the publish is not skipped
        self.run_deploy('--lean', '--app', str(app))
        self.assertEqual(f.read_bytes(), good)

    def test_assets_only_leaves_live_page_alone(self):
        self.publish('FULL0')
        app = self.root / 'lean-s.html'
        app.write_text('<!doctype html><html><title>BluWall Studio</title><body>version S'
                       '<script type="application/octet-stream" id="hd-still-s1-1" data-name="X">data:image/webp;base64,AAAA</script></body></html>', encoding='utf-8')
        self.run_deploy('--lean', '--assets-only', '--app', str(app))
        self.assertEqual(self.live(), 'FULL0')
        self.assertEqual(len(list((self.share / 'assets').glob('*.txt.gz'))), 1)

    def test_live_file_never_missing(self):
        self.publish('A')
        big = self.root / 'big.html'
        big.write_text('<html><title>BluWall</title>' + 'x' * 30_000_000 + 'version BIG<</html>', encoding='utf-8')
        live, misses, stop = self.share / 'index.html', [], []

        def watch():
            while not stop:
                if not live.exists():
                    misses.append(1)
        t = threading.Thread(target=watch); t.start()
        try:
            self.run_deploy('--app', str(big)); self.run_deploy('--rollback')
        finally:
            stop.append(1); t.join()
        self.assertEqual(misses, []); self.assertEqual(self.live(), 'A')


if __name__ == '__main__':
    unittest.main(verbosity=2)
