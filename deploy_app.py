#!/usr/bin/env python3
"""Send the current BluWall Studio to your Unraid server (Option B: the app never goes to GitHub).

  python deploy_app.py                 publish Downloads\\BluWall\\BluWall Studio.html
  python deploy_app.py --lean          publish the small hosted page + its artwork files (needs a server that serves /assets)
  python deploy_app.py --rollback      put the previous version back
  python deploy_app.py --list          show the versions kept on the server

The target is the  bluwall-app  share on your Unraid, e.g. \\\\<your-server>\\bluwall-app. It is read from (first match):
  --share,  the BLUWALL_SHARE environment variable,  or the file  .deploy-target  next to this script (one line,
  never committed: it is in .gitignore, so your server's address stays on this PC).
Safe publishing:
  1. copy to a hidden temp file on the share
  2. read it back and compare SHA-256 with the original (catches a broken transfer)
  3. copy the live index.html into old-versions/ (last 10 kept), then atomically rename the temp file over it
     -> nobody ever loads a half-copied app; open tabs show "New BluWall version ready · Reload"
Your collection, photos and sign-ins are in a different folder (appdata/bluwall) that this never touches.
"""
import argparse
import datetime
import hashlib
import os
import shutil
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / 'tools'))

DEFAULT_APP = Path.home() / 'Downloads' / 'BluWall' / 'BluWall Studio.html'
KEEP = 10


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for chunk in iter(lambda: f.read(1 << 20), b''):
            h.update(chunk)
    return h.hexdigest()


def looks_like_bluwall(path: Path) -> bool:
    head = path.read_bytes()[:6000].decode('utf-8', 'ignore').lower()
    return '<html' in head and 'bluwall' in head


def stamp() -> str:
    # archive time, microseconds: names sort in the order versions were set aside
    return datetime.datetime.now().strftime('%Y%m%d-%H%M%S-%f')


def swap(tmp: Path, live: Path):
    """Atomic rename of the verified temp file over index.html. Windows can briefly refuse while something
    (antivirus, a reader) holds the file, so retry for a few seconds; on failure the live app is left as it was."""
    for i in range(20):
        try:
            os.replace(tmp, live)
            return
        except PermissionError:
            time.sleep(0.15 * (i + 1) if i < 10 else 1.0)
    tmp.unlink(missing_ok=True)
    raise SystemExit('The app file is busy on the server, so nothing was changed. Try again in a moment.')


def versions(share: Path):
    """Rollback stack, oldest first. Only versions that were live before a publish; never rejected ones."""
    return sorted((share / 'old-versions').glob('index-*.html'))


def stage_assets(app: Path, share: Path):
    """Split the full app into a small page + asset files and copy only the assets the share does not have yet
    (contents compared, not sizes). Returns the small page text. Nothing live changes: the current index.html is not
    touched, and older small pages keep working because asset names carry a hash of their content and are never
    removed here."""
    import lean_build
    if not app.exists():
        raise SystemExit(f'App not found: {app}')
    if not share.exists():
        raise SystemExit(f'Cannot reach {share}. Is the Unraid share up, and can this PC open it in File Explorer?')
    with open(app, encoding='utf-8', newline='') as fh:
        full = fh.read()
    lean, assets = lean_build.split(full)
    if lean_build.join(lean, assets) != full:
        raise SystemExit('Round trip failed: the small page does not rebuild into the full app, so nothing was sent.')
    dest = share / 'assets'
    dest.mkdir(exist_ok=True)
    new = 0
    for name, body in assets.items():
        blob = lean_build.gz(body)
        f = dest / f'{name}.txt.gz'
        if f.exists() and f.read_bytes() == blob:  # compare the contents, not just the size
            continue
        tmp = dest / f'.incoming-{name}'
        tmp.write_bytes(blob)
        if tmp.read_bytes() != blob:
            tmp.unlink(missing_ok=True)
            raise SystemExit(f'Checksum mismatch copying {name}, so nothing was published.')
        os.replace(tmp, f)
        new += 1
    print(f'Artwork files: {len(assets)} needed, {new} copied, {len(assets) - new} already on the server (contents verified).')
    print('Rollback order: if you ever roll back the server container too, run  python deploy_app.py --rollback  to bring back the full page FIRST.')
    here = Path(__file__).resolve().parent / 'tools'
    for name in ('sw.js', 'manifest.webmanifest'):
        src = here / name
        if src.exists() and (not (share / name).exists() or (share / name).read_bytes() != src.read_bytes()):
            tmp = share / f'.incoming-{name}'
            shutil.copyfile(src, tmp)
            os.replace(tmp, share / name)
            print(f'Offline helper {name} updated on the share.')
    return lean


def publish_lean(app: Path, share: Path):
    lean = stage_assets(app, share)
    with tempfile.TemporaryDirectory() as d:
        page = Path(d) / 'BluWall Studio.html'
        page.write_text(lean, encoding='utf-8', newline='')
        publish(page, share)


def publish(app: Path, share: Path):
    if not app.exists():
        raise SystemExit(f'App not found: {app}')
    if not looks_like_bluwall(app):
        raise SystemExit('That file does not look like BluWall Studio, so nothing was sent.')
    if not share.exists():
        raise SystemExit(f'Cannot reach {share}. Is the Unraid share up, and can this PC open it in File Explorer?')
    old = share / 'old-versions'
    old.mkdir(exist_ok=True)
    live, tmp = share / 'index.html', share / f'.incoming-{int(time.time())}.html'
    want = sha256(app)
    if live.exists() and sha256(live) == want:
        print('The server already has this exact version. Nothing to do.')
        return
    size = app.stat().st_size
    print(f'Copying {size / 1048576:.1f} MB to {share} …', flush=True)
    shutil.copyfile(app, tmp)
    got = sha256(tmp)
    if got != want:
        tmp.unlink(missing_ok=True)
        raise SystemExit('Checksum mismatch after copying, so the live app was left untouched. Try again.')
    if live.exists():  # COPY the current version aside; the live file stays in place until the atomic swap
        shutil.copy2(live, old / f'index-{stamp()}.html')
    swap(tmp, live)  # single rename: index.html is never missing or half-written
    for p in versions(share)[:-KEEP]:
        p.unlink(missing_ok=True)
    print(f'Published. SHA-256 {want[:16]}… verified. {len(versions(share))} earlier version(s) kept for rollback.')
    print('Open BluWall and press Reload when it says a new version is ready.')


def rollback(share: Path):
    vs = versions(share)
    if not vs:
        raise SystemExit('No earlier version on the server.')
    prev, live = vs[-1], share / 'index.html'
    tmp = share / f'.incoming-{int(time.time())}.html'
    shutil.copyfile(prev, tmp)
    if sha256(tmp) != sha256(prev):
        tmp.unlink(missing_ok=True)
        raise SystemExit('Checksum mismatch, so nothing was changed.')
    if live.exists():  # the version being undone is kept aside, but NOT on the rollback stack
        rejected = share / 'old-versions' / 'rolled-back'
        rejected.mkdir(exist_ok=True)
        shutil.copy2(live, rejected / f'undone-{stamp()}.html')
        for p in sorted(rejected.glob('undone-*.html'))[:-KEEP]:
            p.unlink(missing_ok=True)
    swap(tmp, live)
    prev.unlink(missing_ok=True)  # popped off the stack: it is live again
    print(f'Rolled back to the version set aside at {prev.stem[6:]}.')


def local_target():
    f = Path(__file__).resolve().parent / '.deploy-target'
    try:
        return f.read_text(encoding='utf-8').strip() or None
    except OSError:
        return None


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--share', default=os.environ.get('BLUWALL_SHARE') or local_target())
    ap.add_argument('--app', default=os.environ.get('BLUWALL_APP', str(DEFAULT_APP)))
    ap.add_argument('--lean', action='store_true', help='publish the small hosted page and its artwork files')
    ap.add_argument('--assets-only', action='store_true', help='with --lean: copy the artwork files but do not change the live page')
    ap.add_argument('--rollback', action='store_true')
    ap.add_argument('--list', action='store_true')
    a = ap.parse_args()
    if not a.share:
        raise SystemExit('Where is your bluwall-app share? Put it in a file named .deploy-target next to this script, '
                         'e.g.  \\\\<your-server>\\bluwall-app  (or use --share).')
    share = Path(a.share)
    if a.list:
        live = share / 'index.html'
        print('live :', f'{live.stat().st_size / 1048576:.1f} MB, {time.ctime(live.stat().st_mtime)}' if live.exists() else 'none')
        for p in reversed(versions(share)):
            print('kept :', p.name, f'{p.stat().st_size / 1048576:.1f} MB')
        return
    if a.rollback:
        rollback(share)
    elif a.lean and a.assets_only:
        stage_assets(Path(a.app), share)
        print('Artwork files staged. The live page was not changed.')
    elif a.lean:
        publish_lean(Path(a.app), share)
    else:
        publish(Path(a.app), share)


if __name__ == '__main__':
    sys.exit(main())
