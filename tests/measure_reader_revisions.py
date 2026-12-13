"""Compare actual Reader UI results across pinned local distributions and both viewports.

Keeps full result lists and reports positive/negative criteria separately. Fixtures
are authored diagnostics, not real traffic or external search rankings.
"""
import argparse
from collections import Counter
from datetime import datetime, timezone
import hashlib
import json
import re
from pathlib import Path
import sys
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright
from measure_reader import read_results, cases, CASES

HERE = Path(__file__).resolve().parent


def compare(rows, before, after, section=False, negative=False):
    result = dict(n=len(rows), before=0, after=0, gains=0, losses=0, empty_before=0, empty_after=0, changed_result_lists=0, loss_queries=[])
    for query, allowed in rows.items():
        def hit(answers):
            if not answers[query]: return False
            href = answers[query][0][0]
            return (href if section else urlsplit(href).path) in {x if section else urlsplit(x).path for x in allowed}
        old, new = hit(before), hit(after)
        result['before'] += old; result['after'] += new
        result['gains'] += (old and not new) if negative else (new and not old)
        lost = (new and not old) if negative else (old and not new)
        result['losses'] += lost
        if lost: result['loss_queries'].append(query)
        result['empty_before'] += not before[query]; result['empty_after'] += not after[query]
        result['changed_result_lists'] += before[query] != after[query]
    return result


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--baseline',type=Path,required=True)
    parser.add_argument('--before',type=Path,required=True)
    parser.add_argument('--previous-release',type=Path,help='Optional intervening release; reuse its earlier revised rows only after verifying all bytes')
    parser.add_argument('--after',type=Path,required=True)
    parser.add_argument('--output',type=Path,required=True)
    parser.add_argument('--chromium',help='Optional browser binary; otherwise use Playwright Chromium')
    parser.add_argument('--reuse-baselines',type=Path,help='Reuse earlier raw baseline results only after verifying their exact manifest and all pinned file bytes')
    args=parser.parse_args()
    suites={'pages':{q:['/'+slug] for _,_,slug,q in cases()}}
    suites['pages'].update({q:['/'+slug] for _,slug,q in CASES})
    for name,rows in json.loads((HERE/'reader_sections.json').read_text()).items():
        suites[name]={r['q']:r['acceptable'] for r in rows}
    practice=json.loads((HERE/'practice_queries.json').read_text())
    practice_suites={name:{r[2]:r[3] for r in practice if r[0]==name} for name in sorted({r[0] for r in practice})}
    queries=[q for rows in suites.values() for q in rows]+[r[2] for r in practice]
    if len(queries)!=len(set(queries)):raise ValueError('Overlapping query strings')
    paths={'production':args.baseline.resolve(),'previous_candidate':args.before.resolve()}
    if args.previous_release:paths['previous_release']=args.previous_release.resolve()
    paths['revised']=args.after.resolve()
    result={'utc':datetime.now(timezone.utc).isoformat(),'scope':'Actual search UI with exact local byte interception; no site edits; full results retained. Synthetic fixtures; page and section scores overlap.',
            'unique_queries':len(queries),'reader_unique_queries':sum(map(len,suites.values())), 'practice_unique_queries':len(practice),
            'paths':{k:str(v) for k,v in paths.items()},'versions':{},'comparisons':{}}
    args.output.parent.mkdir(parents=True,exist_ok=True)
    def save():args.output.write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n')
    reused=json.loads(args.reuse_baselines.read_text()) if args.reuse_baselines else None
    if reused:result['baseline_reuse']={'path':str(args.reuse_baselines),'sha256':hashlib.sha256(args.reuse_baselines.read_bytes()).hexdigest()}
    with sync_playwright() as pw:
        browser=pw.chromium.launch(executable_path=args.chromium)
        result['browser']=browser.version
        for version,root in paths.items():
            manifest_bytes=(root/'integrity-manifest.json').read_bytes()
            manifest_hash=hashlib.sha256(manifest_bytes).hexdigest()
            home=(root/'index.html').read_text();tag=re.search(r'<script\b[^>]*\bid="site-runtime"[^>]*>',home)[0]
            reader_path=re.search(r'\bsrc="([^"]+)"',tag)[1];reader_bytes=(root/reader_path.lstrip('/')).read_bytes()
            receipt={'home_sha256':hashlib.sha256(home.encode()).hexdigest(),'reader_path':reader_path,'reader_sha256':hashlib.sha256(reader_bytes).hexdigest()}
            search_tag=re.search(r'<meta\b[^>]*\bname="guide-search-resource"[^>]*>',home)[0]
            search_path=re.search(r'\bcontent="([^"]+)"',search_tag)[1]
            receipt.update(search_path=search_path,search_sha256=hashlib.sha256((root/search_path.lstrip('/')).read_bytes()).hexdigest())
            engine=re.search(rb'const GUIDE_SEARCH_ENGINE = (\{[^\n]+\});',reader_bytes)
            if engine:
                config=json.loads(engine[1]);receipt['engine']=config;receipt['engine_sha256']=hashlib.sha256((root/config['src'].lstrip('/')).read_bytes()).hexdigest()
            if reused and version!='revised':
                previous=reused['versions']['revised' if version=='previous_release' else version]
                assert previous['manifest_sha256']==manifest_hash, 'baseline manifest changed'
                for rel,record in json.loads(manifest_bytes)['files'].items():
                    data=(root/rel.lstrip('/')).read_bytes()
                    assert len(data)==record['bytes'] and hashlib.sha256(data).hexdigest()==record['sha256'], 'baseline bytes changed: '+rel
                result['versions'][version]={**previous,'runtime_receipt':receipt,'raw_results_reused':True}
                print(version,'reused after exact file verification',flush=True);continue
            result['versions'][version]={'manifest_sha256':manifest_hash,'runtime_receipt':receipt,'results':{}}
            for mobile in [False,True]:
                viewport='mobile' if mobile else 'desktop'
                print(version,viewport,'starting',len(queries),'queries',flush=True)
                result['versions'][version]['results'][viewport]=read_results(browser,root,queries,mobile)
                save();print(version,viewport,'complete',flush=True)
            result['versions'][version]['mobile_desktop_exact_results_agree']=result['versions'][version]['results']['mobile']==result['versions'][version]['results']['desktop']
        browser.close()
    for before in (name for name in paths if name != 'revised'):
        old=result['versions'][before]['results']['desktop'];new=result['versions']['revised']['results']['desktop']
        comparison={'reader':{},'practice':{}}
        for name,rows in suites.items():
            comparison['reader'][name]={'page':compare(rows,old,new)}
            if name!='pages':comparison['reader'][name]['section']=compare(rows,old,new,section=True)
        for name,rows in practice_suites.items():
            comparison['practice'][name]=compare(rows,old,new,negative=name.endswith('negative'))
        result['comparisons'][before+'_to_revised']=comparison
    result['completed_utc']=datetime.now(timezone.utc).isoformat();save()
    print(json.dumps({'mobile_desktop':{v:r['mobile_desktop_exact_results_agree'] for v,r in result['versions'].items()},'comparisons':result['comparisons']},ensure_ascii=False,indent=2))


if __name__=='__main__':main()
