"""Check/update only the lazy search asset name and its SRI binding in the Reader.

Does not rename the initial Reader, rewrite HTML/guide payloads, or seal dist.
Those remain the release integrator's responsibility.
"""
import argparse,base64,hashlib,json,re
from pathlib import Path


def main():
    cli=argparse.ArgumentParser(description=__doc__);cli.add_argument('dist',type=Path,nargs='?',default=Path('dist'));cli.add_argument('--write',action='store_true');args=cli.parse_args()
    dist=args.dist.resolve();home=(dist/'index.html').read_text()
    script=re.search(r'<script\b[^>]*\bid="site-runtime"[^>]*>',home)[0]
    reader=dist/re.search(r'\bsrc="([^"]+)"',script)[1].lstrip('/')
    source=reader.read_text();match=re.search(r'const GUIDE_SEARCH_ENGINE = (\{[^\n]+\});',source)
    config=json.loads(match[1]);old=dist/config['src'].lstrip('/');data=old.read_bytes()
    assert old.is_relative_to(dist/'assets') and re.fullmatch(r'guide-search-engine\.[a-f0-9]{12}\.js',old.name)
    new=old.with_name('guide-search-engine.'+hashlib.sha256(data).hexdigest()[:12]+'.js')
    updated={'src':'/'+new.relative_to(dist).as_posix(),'integrity':'sha384-'+base64.b64encode(hashlib.sha384(data).digest()).decode()}
    changed=config!=updated
    if changed and args.write:
        if old!=new:
            if new.exists() and new.read_bytes()!=data:raise ValueError('Conflicting existing asset')
            old.rename(new)
        source=source[:match.start(1)]+json.dumps(updated)+source[match.end(1):];reader.write_text(source)
    print(json.dumps({'changed':changed,'written':changed and args.write,'engine':updated,
                      'reader':reader.relative_to(dist).as_posix(),'reader_sha256':hashlib.sha256(reader.read_bytes()).hexdigest(),
                      'reader_integrity':'sha384-'+base64.b64encode(hashlib.sha384(reader.read_bytes()).digest()).decode()},indent=2))
    if changed and not args.write:raise SystemExit(1)


if __name__=='__main__':main()
