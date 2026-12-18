#!/usr/bin/env python3
"""BluWall Studio server: serves the app and keeps ONE private collection (plus your artwork) on Unraid.

Stdlib only (no pip). Config via environment:
  BLUWALL_PASSPHRASE  required  12+ characters. Only used to pair a new device; each device then gets its own key.
  BLUWALL_DATA        /data     collection.json, versions/, art/, devices.json live here (map to /mnt/user/appdata/bluwall)
  BLUWALL_WEB         /app-web  folder holding index.html (BluWall Studio). On Unraid: the bluwall-app share, mounted read-only.
                                old-versions/ inside it holds earlier app versions (written by deploy_app.py, never by the server)
  BLUWALL_PORT        8080
  BLUWALL_KEEP        300       previous collection versions to keep
  BLUWALL_MAX_MB      64        largest collection upload
  BLUWALL_ART_MAX_MB  40        largest single artwork upload
  (the app version reported in /api/health is the size + time of index.html, so open tabs notice a new app and offer a reload)
  (BLUEWALL_TOKEN is accepted as an old name for BLUWALL_PASSPHRASE.)

API (JSON). Everything except GET /, /api/health and POST /api/pair needs  Authorization: Bearer <device key>.
  GET    /api/health                 {ok, auth, app, appVersion, server, publicUrl}
  PUT    /api/public-url  {url}      the https address a signed-in browser is using (so the plain-http page can link to it)
  GET    /favicon.ico, /icon.png, /apple-touch-icon.png   the BluWall logo (browser tab, phone home screen)
  POST   /api/pair     {passphrase, device}  -> {token, id, device}     (pairs this browser; token is shown once)
  GET    /api/devices                [{id, device, created, lastSeen, current}]
  DELETE /api/devices/<id>           revoke a device (its key stops working immediately)
  GET    /api/collection             {version, updatedAt, device, data}   (version 0 + data null when empty)
  PUT    /api/collection  {baseVersion, data}   409 {error:'conflict', current} if baseVersion is stale
  GET    /api/versions               [{version, updatedAt, device, bytes}] newest first
  GET    /api/versions/<n>           {version, updatedAt, device, data}
  POST   /api/restore/<n>            make version n the newest (current kept in history)
  GET    /api/art                    {items:{key:{hash, tint, updatedAt, bytes}}, deleted:{key:deletedAt}}
  GET    /api/art/<key>              {src, tint, hash, updatedAt}
  PUT    /api/art/<key>  {src, tint} {hash, updatedAt}
  DELETE /api/art/<key>              removes it everywhere (old file kept in art/.trash)
Artwork keys look like  s1-12:front  (slot = front|spine|back|open|disc).
"""
import gzip
import hashlib
import hmac
import json
import os
import re
import secrets
import tempfile
import threading
import time
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote

env = os.environ.get
PASSPHRASE = env('BLUWALL_PASSPHRASE') or env('BLUEWALL_TOKEN', '')
DATA = Path(env('BLUWALL_DATA', '/data')).resolve()
WEB = Path(env('BLUWALL_WEB', '/app-web')).resolve()
STATIC = Path(env('BLUWALL_STATIC', Path(__file__).resolve().parent / 'static')).resolve()
PORT = int(env('BLUWALL_PORT', '8080'))
KEEP = max(5, int(env('BLUWALL_KEEP', '300')))
MAX_BYTES = int(float(env('BLUWALL_MAX_MB', '64')) * 1048576)
ART_MAX = int(float(env('BLUWALL_ART_MAX_MB', '40')) * 1048576)
SERVER_VERSION = env('BLUWALL_SERVER_VERSION', 'dev')
HOME_NETWORK = env('BLUWALL_HOME_NETWORK', '0') == '1'
ASSET_RE = re.compile(r'/assets/([A-Za-z0-9_.-]{1,120})\.txt')  # the app's lazy picture files; nothing else is served from here
PWA_FILES = {'/sw.js': ('sw.js', 'text/javascript; charset=utf-8'), '/manifest.webmanifest': ('manifest.webmanifest', 'application/manifest+json')}  # tiny files that sit beside index.html on the app share
ICONS = {'/favicon.ico': 'icon-256.png', '/icon.png': 'icon-512.png', '/apple-touch-icon.png': 'icon-256.png'}
TRASH_KEEP = 300

LOCK = threading.Lock()
CURRENT = DATA / 'collection.json'
VERSIONS = DATA / 'versions'
ART = DATA / 'art'
TRASH = ART / '.trash'
ART_INDEX = ART / 'index.json'
DEVICES = DATA / 'devices.json'
PUBLIC_URL = DATA / 'public-url.txt'
PUBLIC_RE = re.compile(r'^https://[A-Za-z0-9.-]{1,253}(:\d{1,5})?$')
DEVICE_RE = re.compile(r'^[\w .:@()\'-]{1,40}$')
ART_KEY_RE = re.compile(r'^[A-Za-z0-9_-]{1,64}:(front|spine|back|open|disc)$')
ART_SRC_RE = re.compile(r'^data:image/(jpeg|webp|png);base64,[A-Za-z0-9+/=]+$')
TINT_RE = re.compile(r'^#[0-9a-fA-F]{6}$')
_fails = {}


# ---------- storage helpers ----------
def atomic_write(path: Path, payload) -> int:
    path.parent.mkdir(parents=True, exist_ok=True)
    raw = json.dumps(payload, separators=(',', ':')).encode('utf-8')
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix='.tmp-')
    try:
        with os.fdopen(fd, 'wb') as f:
            f.write(raw)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise
    return len(raw)


def read_json(path: Path, default):
    try:
        return json.loads(path.read_text(encoding='utf-8'))
    except FileNotFoundError:
        return default


def app_version() -> str:
    try:
        st = (WEB / 'index.html').stat()
        return f'{st.st_size:x}-{int(st.st_mtime):x}'
    except OSError:
        return 'missing'


def public_url() -> str:
    u = env('BLUWALL_PUBLIC_URL', '')
    if not u:
        try:
            u = PUBLIC_URL.read_text(encoding='utf-8').strip()
        except OSError:
            u = ''
    return u if PUBLIC_RE.match(u or '') else ''


def now_ms() -> int:
    return int(time.time() * 1000)


def read_current() -> dict:
    return read_json(CURRENT, {'version': 0, 'updatedAt': None, 'device': None, 'data': None})


def version_path(n: int) -> Path:
    return VERSIONS / f'{n:08d}.json'


def commit(data, device: str) -> dict:
    """Caller holds LOCK."""
    cur = read_current()
    entry = {'version': cur['version'] + 1, 'updatedAt': now_ms(), 'device': device, 'data': data}
    atomic_write(version_path(entry['version']), entry)
    atomic_write(CURRENT, entry)
    for p in sorted(VERSIONS.glob('*.json'))[:-KEEP]:
        try:
            p.unlink()
        except OSError:
            pass
    return entry


def valid_collection(data) -> bool:
    return (isinstance(data, dict) and isinstance(data.get('shelfItems'), list) and isinstance(data.get('vinylItems'), list)
            and all(isinstance(x, dict) and isinstance(x.get('id'), str) for x in data['shelfItems'] + data['vinylItems']))


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode('utf-8')).hexdigest()


def art_file(key: str) -> Path:
    return ART / (key.replace(':', '__') + '.json')


def to_trash(path: Path, key: str):
    if not path.exists():
        return
    TRASH.mkdir(parents=True, exist_ok=True)
    os.replace(path, TRASH / f"{key.replace(':', '__')}--{now_ms()}.json")
    for p in sorted(TRASH.glob('*.json'), key=lambda p: p.stat().st_mtime)[:-TRASH_KEEP]:
        try:
            p.unlink()
        except OSError:
            pass


class Handler(SimpleHTTPRequestHandler):
    server_version = 'BluWall/2'
    protocol_version = 'HTTP/1.1'

    def __init__(self, *a, **kw):
        super().__init__(*a, directory=str(WEB), **kw)

    def log_message(self, fmt, *args):  # never logs bodies or keys
        print('%s %s' % (self.address_string(), fmt % args), flush=True)

    def end_headers(self):
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.send_header('Referrer-Policy', 'no-referrer')
        if self.path.startswith('/api/'):
            self.send_header('Cache-Control', 'no-store')
        elif self.path in ('/', '/index.html'):
            self.send_header('Cache-Control', 'no-cache')  # revalidate so app updates show on the next reload
        super().end_headers()

    # ---------- helpers ----------
    def send_json(self, code, obj):
        raw = json.dumps(obj, separators=(',', ':')).encode('utf-8')
        self.send_response(code)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Content-Length', str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def too_many(self) -> bool:
        ip = self.client_address[0]
        recent = [t for t in _fails.get(ip, []) if time.time() - t < 60]
        _fails[ip] = recent
        if len(recent) >= 10:
            self.send_json(429, {'error': 'too many attempts, wait a minute'})
            return True
        return False

    def failed(self, msg):
        _fails.setdefault(self.client_address[0], []).append(time.time())
        self.send_json(401, {'error': msg})

    def auth(self):
        """Returns the device record or None (response already sent)."""
        if self.too_many():
            return None
        h = self.headers.get('Authorization', '')
        given = h[7:] if h.startswith('Bearer ') else ''
        if given:
            hashed = token_hash(given)
            with LOCK:
                devs = read_json(DEVICES, [])
                for d in devs:
                    if hmac.compare_digest(d['hash'], hashed):
                        if now_ms() - d.get('lastSeen', 0) > 60000:
                            d['lastSeen'] = now_ms()
                            atomic_write(DEVICES, devs)
                        return d
        self.failed('device not recognised: sign in again')
        return None

    def body(self, limit=MAX_BYTES):
        n = int(self.headers.get('Content-Length') or 0)
        if n > limit:
            self.close_connection = True  # body left unread: don't reuse this connection
            self.send_json(413, {'error': f'upload larger than {max(1, limit // 1048576)} MB'})
            return None
        try:
            b = json.loads(self.rfile.read(n) or b'{}')
        except ValueError:
            self.send_json(400, {'error': 'invalid JSON'})
            return None
        if not isinstance(b, dict):
            self.send_json(400, {'error': 'expected a JSON object'})
            return None
        return b

    def route(self):
        return unquote(self.path.split('?', 1)[0])

    # ---------- GET ----------
    def do_GET(self):
        path = self.route()
        if path == '/api/health':
            return self.send_json(200, {'ok': True, 'auth': bool(PASSPHRASE), 'app': 'bluwall', 'appVersion': app_version(), 'server': SERVER_VERSION, 'assets': True, 'offline': True, 'publicUrl': public_url(), 'homeNetwork': HOME_NETWORK})
        if path.startswith('/api/'):
            dev = self.auth()
            if not dev:
                return
            if path == '/api/collection':
                with LOCK:
                    return self.send_json(200, read_current())
            if path == '/api/versions':
                out = []
                for p in sorted(VERSIONS.glob('*.json'), reverse=True):
                    try:
                        e = json.loads(p.read_text(encoding='utf-8'))
                        out.append({'version': e['version'], 'updatedAt': e['updatedAt'], 'device': e['device'], 'bytes': p.stat().st_size})
                    except (OSError, ValueError, KeyError):
                        continue
                return self.send_json(200, out)
            m = re.fullmatch(r'/api/versions/(\d{1,8})', path)
            if m:
                p = version_path(int(m.group(1)))
                if not p.exists():
                    return self.send_json(404, {'error': 'no such version'})
                return self.send_json(200, json.loads(p.read_text(encoding='utf-8')))
            if path == '/api/devices':
                with LOCK:
                    devs = read_json(DEVICES, [])
                return self.send_json(200, [{'id': d['id'], 'device': d['device'], 'created': d['created'], 'lastSeen': d.get('lastSeen'),
                                             'current': d['id'] == dev['id']} for d in devs])
            if path == '/api/art':
                with LOCK:
                    return self.send_json(200, read_json(ART_INDEX, {'items': {}, 'deleted': {}}))
            m = re.fullmatch(r'/api/art/(.+)', path)
            if m and ART_KEY_RE.match(m.group(1)):
                f = art_file(m.group(1))
                if not f.exists():
                    return self.send_json(404, {'error': 'no such artwork'})
                raw = f.read_bytes()
                self.send_response(200)
                self.send_header('Content-Type', 'application/json; charset=utf-8')
                self.send_header('Content-Length', str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)
                return
            return self.send_json(404, {'error': 'not found'})
        if path in PWA_FILES:
            return self.send_pwa(path)
        am = ASSET_RE.fullmatch(path)
        if am:
            return self.send_asset(am.group(1))
        if path in ICONS:
            f = STATIC / ICONS[path]
            if not f.exists():
                return self.send_json(404, {'error': 'not found'})
            raw = f.read_bytes()
            self.send_response(200)
            self.send_header('Content-Type', 'image/png')
            self.send_header('Content-Length', str(len(raw)))
            self.send_header('Cache-Control', 'public, max-age=86400')
            self.end_headers()
            self.wfile.write(raw)
            return
        if path in ('/', ''):
            self.path = '/index.html'
        elif path != '/index.html':
            return self.send_json(404, {'error': 'not found'})  # only the app itself is public
        return super().do_GET()

    def send_pwa(self, path):
        name, ctype = PWA_FILES[path]
        f = WEB / name
        if not f.is_file():
            return self.send_json(404, {'error': 'not found'})
        raw = f.read_bytes()
        self.send_response(200)
        self.send_header('Content-Type', ctype)
        self.send_header('Content-Length', str(len(raw)))
        self.send_header('Cache-Control', 'no-cache')
        if path == '/sw.js':
            self.send_header('Service-Worker-Allowed', '/')
        self.end_headers()
        self.wfile.write(raw)

    def send_asset(self, name):
        f = (WEB / 'assets' / (name + '.txt.gz'))
        if f.parent != (WEB / 'assets') or not f.is_file():
            return self.send_json(404, {'error': 'not found'})
        raw = f.read_bytes()
        gz = 'gzip' in (self.headers.get('Accept-Encoding') or '').lower()
        body = raw if gz else gzip.decompress(raw)
        self.send_response(200)
        self.send_header('Content-Type', 'text/plain; charset=utf-8')
        self.send_header('Content-Length', str(len(body)))
        if gz:
            self.send_header('Content-Encoding', 'gzip')
        self.send_header('Vary', 'Accept-Encoding')
        self.send_header('Cache-Control', 'public, max-age=31536000, immutable')  # the name carries a hash of the content
        self.end_headers()
        self.wfile.write(body)

    def do_HEAD(self):
        if self.route().startswith('/api/'):
            return self.send_json(405, {'error': 'not allowed'})
        if self.route() in ('/', ''):
            self.path = '/index.html'
        return super().do_HEAD()

    # ---------- POST ----------
    def do_POST(self):
        path = self.route()
        if path == '/api/pair':
            if self.too_many():
                return
            b = self.body(65536)
            if b is None:
                return
            given = str(b.get('passphrase') or '')
            if not (PASSPHRASE and given and hmac.compare_digest(given.encode(), PASSPHRASE.encode())):
                return self.failed('wrong passphrase')
            name = str(b.get('device') or '').strip()[:40] or 'Browser'
            if not DEVICE_RE.match(name):
                name = 'Browser'
            token = secrets.token_urlsafe(32)
            rec = {'id': secrets.token_hex(6), 'device': name, 'hash': token_hash(token), 'created': now_ms(), 'lastSeen': now_ms()}
            with LOCK:
                devs = read_json(DEVICES, [])
                devs.append(rec)
                atomic_write(DEVICES, devs)
            return self.send_json(200, {'token': token, 'id': rec['id'], 'device': name})
        m = re.fullmatch(r'/api/restore/(\d{1,8})', path)
        if not m:
            return self.send_json(404, {'error': 'not found'})
        dev = self.auth()
        if not dev:
            return
        p = version_path(int(m.group(1)))
        if not p.exists():
            return self.send_json(404, {'error': 'no such version'})
        with LOCK:
            old = json.loads(p.read_text(encoding='utf-8'))
            e = commit(old['data'], f"restore v{old['version']} by {dev['device']}"[:60])
        return self.send_json(200, {'version': e['version'], 'updatedAt': e['updatedAt'], 'restoredFrom': old['version']})

    # ---------- PUT ----------
    def do_PUT(self):
        path = self.route()
        if path == '/api/public-url':
            if not self.auth():
                return
            b = self.body(4096)
            if b is None:
                return
            u = str(b.get('url') or '').rstrip('/')
            if not PUBLIC_RE.match(u):
                return self.send_json(400, {'error': 'need an https:// address'})
            with LOCK:
                if public_url() != u and not env('BLUWALL_PUBLIC_URL'):
                    PUBLIC_URL.write_text(u, encoding='utf-8')
            return self.send_json(200, {'publicUrl': public_url()})
        if path == '/api/collection':
            dev = self.auth()
            if not dev:
                return
            b = self.body()
            if b is None:
                return
            if not isinstance(b.get('baseVersion'), int) or not valid_collection(b.get('data')):
                return self.send_json(400, {'error': 'need {baseVersion:int, data:{shelfItems:[], vinylItems:[]}}'})
            label = str(b.get('label') or '')[:30]
            with LOCK:
                cur = read_current()
                if b['baseVersion'] != cur['version']:
                    return self.send_json(409, {'error': 'conflict', 'current': cur})
                e = commit(b['data'], (label + ' by ' if label else '') + dev['device'])
            return self.send_json(200, {'version': e['version'], 'updatedAt': e['updatedAt']})
        m = re.fullmatch(r'/api/art/(.+)', path)
        if m and ART_KEY_RE.match(m.group(1)):
            key = m.group(1)
            dev = self.auth()
            if not dev:
                return
            b = self.body(ART_MAX)
            if b is None:
                return
            src, tint = b.get('src'), b.get('tint')
            if not (isinstance(src, str) and ART_SRC_RE.match(src) and isinstance(tint, str) and TINT_RE.match(tint)):
                return self.send_json(400, {'error': 'need {src:"data:image/...;base64,...", tint:"#rrggbb"}'})
            h = hashlib.sha256(src.encode('ascii')).hexdigest()[:24]
            with LOCK:
                idx = read_json(ART_INDEX, {'items': {}, 'deleted': {}})
                if idx['items'].get(key, {}).get('hash') != h:
                    to_trash(art_file(key), key)
                    entry = {'src': src, 'tint': tint, 'hash': h, 'updatedAt': now_ms(), 'device': dev['device']}
                    size = atomic_write(art_file(key), entry)
                    idx['items'][key] = {'hash': h, 'tint': tint, 'updatedAt': entry['updatedAt'], 'bytes': size}
                    idx['deleted'].pop(key, None)
                    atomic_write(ART_INDEX, idx)
                return self.send_json(200, {'hash': h, 'updatedAt': idx['items'][key]['updatedAt']})
        return self.send_json(404, {'error': 'not found'})

    # ---------- DELETE ----------
    def do_DELETE(self):
        path = self.route()
        m = re.fullmatch(r'/api/devices/([0-9a-f]{12})', path)
        if m:
            if not self.auth():
                return
            with LOCK:
                devs = read_json(DEVICES, [])
                left = [d for d in devs if d['id'] != m.group(1)]
                if len(left) == len(devs):
                    return self.send_json(404, {'error': 'no such device'})
                atomic_write(DEVICES, left)
            return self.send_json(200, {'removed': m.group(1)})
        m = re.fullmatch(r'/api/art/(.+)', path)
        if m and ART_KEY_RE.match(m.group(1)):
            key = m.group(1)
            if not self.auth():
                return
            with LOCK:
                idx = read_json(ART_INDEX, {'items': {}, 'deleted': {}})
                to_trash(art_file(key), key)
                idx['items'].pop(key, None)
                idx['deleted'][key] = now_ms()
                atomic_write(ART_INDEX, idx)
            return self.send_json(200, {'deleted': key})
        return self.send_json(404, {'error': 'not found'})


def main():
    if len(PASSPHRASE) < 12:
        raise SystemExit('Set BLUWALL_PASSPHRASE to at least 12 characters.')
    if DATA == WEB or WEB in DATA.parents or DATA in WEB.parents:
        raise SystemExit('BLUWALL_DATA and BLUWALL_WEB must be separate folders, so app updates never touch your data.')
    for d in (VERSIONS, ART):
        d.mkdir(parents=True, exist_ok=True)
    if not (WEB / 'index.html').exists():
        print(f'warning: {WEB}/index.html not found', flush=True)
    srv = ThreadingHTTPServer(('0.0.0.0', PORT), Handler)
    print(f'BluWall on :{PORT}  data={DATA}  app={WEB / "index.html"} ({app_version()})  server={SERVER_VERSION}  keep={KEEP}', flush=True)
    srv.serve_forever()


if __name__ == '__main__':
    main()
