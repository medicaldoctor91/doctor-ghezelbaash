"""Controlled cold/repeat Reader query latency with real local HTTP gzip and Chromium.

Times measure input event to a visible result DOM update, not paint or field CWV.
Each context is fresh; engine/data network requests use normal browser transport.
"""
import argparse
from collections import defaultdict
from datetime import datetime,timezone
import gzip,hashlib,json,mimetypes,re,statistics,threading
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote,urlsplit
from playwright.sync_api import sync_playwright


def server_for(root):
    cache={}
    csp=re.search(r'^\s*Content-Security-Policy:\s*(.+)$',(root/'_headers').read_text(),re.M|re.I)[1]
    for p in root.rglob('*'):
        if not p.is_file():continue
        rel='/'+p.relative_to(root).as_posix();data=p.read_bytes()
        encoded=gzip.compress(data,compresslevel=9,mtime=0) if p.suffix in {'.html','.js','.css','.json','.jsonld','.txt','.csv','.jsonl','.ttl','.xml','.svg','.vtt'} else None
        cache[rel]=(encoded if encoded is not None else data,encoded is not None,mimetypes.guess_type(p.name)[0] or 'application/octet-stream')
    class Handler(BaseHTTPRequestHandler):
        protocol_version='HTTP/1.1'
        def log_message(self,*_):pass
        def do_GET(self):
            path=unquote(urlsplit(self.path).path)
            path='/index.html' if path=='/' else path
            if path not in cache and path+'.html' in cache:path+='.html'
            if path not in cache:self.send_error(404);return
            data,compressed,mime=cache[path]
            self.send_response(200);self.send_header('Content-Type',mime);self.send_header('Content-Length',str(len(data)))
            self.send_header('Cache-Control','no-store');self.send_header('Content-Security-Policy',csp)
            if compressed:self.send_header('Content-Encoding','gzip')
            self.end_headers();self.wfile.write(data)
    server=ThreadingHTTPServer(('127.0.0.1',0),Handler);server.daemon_threads=True
    threading.Thread(target=server.serve_forever,daemon=True).start()
    return server


def measure_query(page,query):
    page.evaluate('''query => {
      const box=document.getElementById('guide-search-input'), list=document.getElementById('guide-search-results');
      window.__readerQueryMeasurement=null;
      list.removeAttribute('data-latency-measured');
      box.addEventListener('input',function start(){
        const t=performance.now();
        const observer=new MutationObserver(()=>{
          const link=list.querySelector('a[href]');
          if(!link||list.hidden||link.getBoundingClientRect().height<=0)return;
          window.__readerQueryMeasurement={query:box.value,ms:performance.now()-t,results:[...list.querySelectorAll('a[href]')].map(a=>[a.pathname+a.hash,a.innerText])};
          observer.disconnect();
          list.setAttribute('data-latency-measured','true');
        });
        observer.observe(list,{childList:true,subtree:true,attributes:true,attributeFilter:['hidden']});
      },{once:true,capture:true});
    }''',query)
    page.get_by_role('searchbox').first.fill(query)
    # A locator wait does not evaluate a string through the page's CSP.
    page.locator('#guide-search-results[data-latency-measured="true"]').wait_for(state='attached')
    return page.evaluate('() => window.__readerQueryMeasurement')


def balanced_orders(labels):
    """Complete blocks balance position and immediate predecessor, not all permutations.

    Four revisions need four periods per block. An odd number of revisions
    needs twice as many periods after reversing the block. The first N permutations can
    systematically keep one revision first, so it is not a balanced design.
    """
    labels=tuple(labels);n=len(labels)
    if not n:raise ValueError('At least one revision is required')
    base=[0]+[(step+1)//2 if step%2 else n-step//2 for step in range(1,n)]
    rows=[tuple(labels[(index+offset)%n] for index in base) for offset in range(n)]
    return rows+[tuple(reversed(row)) for row in rows] if n>1 and n%2 else rows


def main():
    cli=argparse.ArgumentParser(description=__doc__);cli.add_argument('--dist',action='append',required=True,help='label=/absolute/dist');cli.add_argument('--output',type=Path,required=True);cli.add_argument('--chromium',help='Optional browser binary; otherwise use Playwright Chromium');cli.add_argument('--repetitions',type=int,default=6);args=cli.parse_args()
    paths=dict(x.split('=',1) for x in args.dist);servers={name:server_for(Path(path)) for name,path in paths.items()}
    orders=balanced_orders(paths)
    schedule=[orders[repeat%len(orders)] if (repeat//len(orders))%2==0 else tuple(reversed(orders[repeat%len(orders)])) for repeat in range(args.repetitions)]
    out={'utc':datetime.now(timezone.utc).isoformat(),'design':{'viewport':[390,844],'cpu_slowdown':4,'download_bits_per_second':1600000,'upload_bits_per_second':750000,'latency_ms':150,'gzip_level':9,'fresh_context_per_run':True,'requests':'Native browser requests; no request interception','metric':__doc__,'order':'Balanced crossover blocks; alternate complete blocks reverse each order','orders':schedule,'complete_balanced_blocks':args.repetitions%len(orders)==0},'runs':[],'source_assets':{}}
    for name,path in paths.items():
        root=Path(path);home=(root/'index.html').read_text();tag=re.search(r'<script\b[^>]*\bid="site-runtime"[^>]*>',home)[0]
        reader=root/re.search(r'\bsrc="([^"]+)"',tag)[1].lstrip('/');data=reader.read_bytes()
        out['source_assets'][name]={'home_sha256':hashlib.sha256(home.encode()).hexdigest(),'reader_sha256':hashlib.sha256(data).hexdigest(),'reader_gzip9_bytes':len(gzip.compress(data,compresslevel=9,mtime=0))}
        for kind,pattern in [('search','guide-search.*.json'),('engine','guide-search-engine.*.js')]:
            matches=[f for f in (root/'assets').glob(pattern)
                     if '/assets/' + f.name in (home if kind == 'search' else data.decode())]
            assert len(matches)<=1,(kind,matches)
            if matches:
                blob=matches[0].read_bytes();out['source_assets'][name][kind]={'path':'/assets/'+matches[0].name,'bytes':len(blob),'gzip9_bytes':len(gzip.compress(blob,compresslevel=9,mtime=0)),'sha256':hashlib.sha256(blob).hexdigest()}
    args.output.parent.mkdir(parents=True,exist_ok=True)
    try:
        with sync_playwright() as pw:
            browser=pw.chromium.launch(executable_path=args.chromium);out['browser']=browser.version
            for repeat in range(args.repetitions):
                for version in schedule[repeat]:
                    errors=[];context=browser.new_context(viewport={'width':390,'height':844},is_mobile=True,has_touch=True,service_workers='block',reduced_motion='reduce')
                    page=context.new_page();page.set_default_timeout(20000);page.on('pageerror',lambda exc:errors.append(str(exc)))
                    cdp=context.new_cdp_session(page);cdp.send('Network.enable');cdp.send('Network.setCacheDisabled',{'cacheDisabled':True})
                    cdp.send('Network.emulateNetworkConditions',{'offline':False,'latency':150,'downloadThroughput':1600000/8,'uploadThroughput':750000/8,'connectionType':'cellular4g'})
                    cdp.send('Emulation.setCPUThrottlingRate',{'rate':4})
                    origin='http://127.0.0.1:'+str(servers[version].server_port)
                    page.goto(origin+'/',wait_until='load');page.evaluate('() => document.fonts.ready')
                    before=page.evaluate("() => performance.getEntriesByType('resource').map(r=>r.name)")
                    cold=measure_query(page,'پزشک بوتاکس');warm=measure_query(page,'دکتر سعید قزلباش')
                    resources=page.evaluate("() => performance.getEntriesByType('resource').map(r=>({path:new URL(r.name).pathname,encodedBytes:r.encodedBodySize,decodedBytes:r.decodedBodySize,duration:r.duration}))")
                    row={'version':version,'repeat':repeat+1,'cold':cold,'repeat_query':warm,'resource_observations':resources,'search_requests_before_query':sum('guide-search.' in u or 'guide-search-engine.' in u for u in before),'page_errors':errors}
                    assert not errors, errors
                    assert cold['query']=='پزشک بوتاکس' and warm['query']=='دکتر سعید قزلباش'
                    assert cold['results'] and warm['results']
                    assert row['search_requests_before_query']==0, row
                    out['runs'].append(row);context.close();args.output.write_text(json.dumps(out,ensure_ascii=False,indent=2)+'\n')
                    print(json.dumps({'version':version,'repeat':repeat+1,'cold_ms':cold['ms'],'repeat_ms':warm['ms'],'errors':errors}),flush=True)
            browser.close()
    finally:
        for server in servers.values():server.shutdown();server.server_close()
    out['summary']={}
    for version in paths:
        rows=[r for r in out['runs'] if r['version']==version]
        out['summary'][version]={phase:{'n':len(rows),'median_ms':statistics.median(r[phase]['ms'] for r in rows),'min_ms':min(r[phase]['ms'] for r in rows),'max_ms':max(r[phase]['ms'] for r in rows)} for phase in ['cold','repeat_query']}
    out['completed_utc']=datetime.now(timezone.utc).isoformat();args.output.write_text(json.dumps(out,ensure_ascii=False,indent=2)+'\n');print(json.dumps(out['summary'],indent=2))


if __name__=='__main__':main()
