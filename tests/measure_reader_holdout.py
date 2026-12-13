"""Run an independently supplied query holdout once per local revision; preserve raw results."""
import argparse
from datetime import datetime,timezone
import hashlib,json,re
from pathlib import Path
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright
from measure_reader import read_results
from measure_practice import normalized


def main():
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument('fixture',type=Path);cli.add_argument('--dist',action='append',required=True,help='label=/absolute/dist')
    cli.add_argument('--development',action='store_true',help='Labels were already used to refine the implementation');cli.add_argument('--output',type=Path,required=True);cli.add_argument('--chromium',help='Optional browser binary; otherwise use Playwright Chromium')
    args=cli.parse_args();rows=json.loads(args.fixture.read_text());queries=[r['q'] for r in rows]
    assert len(queries)==len(set(map(normalized,queries))), 'duplicate holdout query'
    for r in rows:assert ('acceptable_pages' in r)^('forbidden_pages' in r),r['id']
    out={'utc':datetime.now(timezone.utc).isoformat(),'fixture_sha256':hashlib.sha256(args.fixture.read_bytes()).hexdigest(),
         'scope':('Development regression fixture; labels already informed implementation. Not independent evaluation.' if args.development else 'Independent authored holdout supplied after rule freeze; desktop viewport; one pass per revision. This is not real user traffic. No tuning after results.'),
         'unique_queries':len(rows),'versions':{}}
    with sync_playwright() as pw:
        browser=pw.chromium.launch(executable_path=args.chromium);out['browser']=browser.version
        for item in args.dist:
            label,path=item.split('=',1);root=Path(path).resolve();home=(root/'index.html').read_text();tag=re.search(r'<script\b[^>]*\bid="site-runtime"[^>]*>',home)[0];runtime=root/re.search(r'\bsrc="([^"]+)"',tag)[1].lstrip('/');raw=read_results(browser,Path(path).resolve(),queries,False);checked=[]
            for r in rows:
                first=urlsplit(raw[r['q']][0][0]).path if raw[r['q']] else None
                negative='forbidden_pages' in r
                ok=first not in r['forbidden_pages'] if negative else first in r['acceptable_pages']
                checked.append({**r,'first_path':first,'results':raw[r['q']],'negative':negative,'pass':ok})
            out['versions'][label]={'runtime_sha256':hashlib.sha256(runtime.read_bytes()).hexdigest(),'rows':checked,'positive_hits':sum(r['pass'] for r in checked if not r['negative']),
                                     'positive_count':sum(not r['negative'] for r in checked),'forbidden_hits':sum(not r['pass'] for r in checked if r['negative']),
                                     'negative_count':sum(r['negative'] for r in checked)}
            print(label,{k:v for k,v in out['versions'][label].items() if k!='rows'},flush=True)
        browser.close()
    args.output.write_text(json.dumps(out,ensure_ascii=False,indent=2)+'\n')
    print(json.dumps({'revised_misses':[{'id':r['id'],'q':r['q'],'first_path':r['first_path']} for r in out['versions'].get('revised',{}).get('rows',[]) if not r['pass']]},ensure_ascii=False,indent=2))


if __name__=='__main__':main()
