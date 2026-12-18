#!/usr/bin/env python3
"""Split the full single-file BluWall app into a small hosted page plus asset files.

  python lean_build.py FULL.html OUT_DIR      writes OUT_DIR/index.html and OUT_DIR/assets/<name>.txt.gz
  python lean_build.py --check FULL.html      round-trip test only

Every lazy block (a <script> tag holding artwork or the SteelBook database) becomes an empty tag with
data-lazy="<name>", where <name> is <id>.<first 12 hex of the SHA-256 of its text>. File names change only
when the content changes, so the files can be cached for a year and an older index.html keeps working.
The tool contains no personal data; the collection never leaves your own machines.
"""
import gzip, hashlib, re, sys
from pathlib import Path

TAG = re.compile(r'<script((?:\s+[a-zA-Z:-]+="[^"]*")*)>(.*?)</script>', re.S)


def lazy_candidate(attrs: str):
    m = re.search(r'\bid="([^"]+)"', attrs)
    if not m:
        return None
    id_ = m.group(1)
    if 'application/octet-stream' in attrs or id_ == 'sb-db':
        return id_
    return None


def split(full: str):
    assets = {}

    def rep(m):
        attrs, body = m.group(1), m.group(2)
        id_ = lazy_candidate(attrs)
        if not id_ or not body.strip() or 'data-lazy=' in attrs:
            return m.group(0)
        name = f"{id_}.{hashlib.sha256(body.encode('utf-8')).hexdigest()[:12]}"
        assets[name] = body
        return f'<script{attrs} data-lazy="{name}"></script>'
    return TAG.sub(rep, full), assets


def join(lean: str, assets: dict):
    def rep(m):
        attrs = m.group(1)
        mm = re.search(r'\sdata-lazy="([^"]+)"', attrs)
        if not mm:
            return m.group(0)
        return f'<script{attrs.replace(mm.group(0), "")}>{assets[mm.group(1)]}</script>'
    return TAG.sub(rep, lean)


def gz(text: str) -> bytes:
    return gzip.compress(text.encode('utf-8'), 9, mtime=0)


def main():
    a = sys.argv[1:]
    check = a and a[0] == '--check'
    if check:
        a = a[1:]
    if not a:
        raise SystemExit(__doc__)
    with open(a[0], encoding='utf-8', newline='') as fh:
        full = fh.read()
    lean, assets = split(full)
    if join(lean, assets) != full:
        raise SystemExit('Round trip failed: rebuilding the full page from the lean page does not match. Nothing written.')
    print(f'lean page {len(lean.encode("utf-8"))/1e6:.2f} MB, {len(assets)} assets, '
          f'{sum(len(v) for v in assets.values())/1e6:.1f} MB raw; round trip identical')
    if check:
        return
    out = Path(a[1])
    (out / 'assets').mkdir(parents=True, exist_ok=True)
    for name, body in assets.items():
        f = out / 'assets' / f'{name}.txt.gz'
        if not f.exists():
            f.write_bytes(gz(body))
    (out / 'index.html').write_text(lean, encoding='utf-8', newline='')
    gzsize = sum(f.stat().st_size for f in (out / 'assets').glob('*.txt.gz'))
    print(f'wrote {out} (assets gzip {gzsize/1e6:.1f} MB)')


if __name__ == '__main__':
    main()
