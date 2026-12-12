"""Real cross-origin browser fetches against a running Worker. No CSP bypass."""
import sys,json,threading,http.server,datetime,os
from pathlib import Path
from playwright.sync_api import sync_playwright
origin=sys.argv[1].rstrip('/')
class Page(http.server.BaseHTTPRequestHandler):
 def do_GET(self):
  body=b'<!doctype html><meta charset="utf-8"><title>Public conditional CORS test</title>'
  self.send_response(200);self.send_header('Content-Type','text/html');self.send_header('Content-Length',str(len(body)));self.end_headers();self.wfile.write(body)
 def log_message(self,*args):pass
server=http.server.ThreadingHTTPServer(('127.0.0.1',0),Page)
threading.Thread(target=server.serve_forever,daemon=True).start()
result={'utc':datetime.datetime.now(datetime.UTC).isoformat(),'target':origin,'client_origin':'http://127.0.0.1:'+str(server.server_port),'scope':'Default Chromium security, actual cross-origin fetch and browser-enforced preflight. Public GET/HEAD only; deliberate rejected POST and Authorization probes.'}
try:
 with sync_playwright() as pw:
  executable=os.environ.get('CHROMIUM_EXECUTABLE','/tmp/chromium')
  browser=pw.chromium.launch(executable_path=executable,headless=True)
  result['browser']=browser.version;page=browser.new_page();page.set_default_timeout(15000)
  wire=[];cdp=page.context.new_cdp_session(page);cdp.send('Network.enable')
  cdp.on('Network.requestWillBeSent',lambda e:wire.append({'method':e['request']['method'],'url':e['request']['url'],'headers':{k:v for k,v in e['request'].get('headers',{}).items() if k.lower() in ['origin','access-control-request-method','access-control-request-headers']}}) if e['request']['url'].startswith(origin) else None)
  page.goto(result['client_origin'])
  result['checks']=page.evaluate('''async origin => {
   const url=origin+'/answers.txt';const rows=[];
   async function read(label,options={}){const r=await fetch(url,{cache:'no-store',credentials:'omit',...options});const b=await r.arrayBuffer();const row={label,status:r.status,type:r.type,bytes:b.byteLength,etag:r.headers.get('etag'),range:r.headers.get('content-range'),digest:r.headers.get('content-digest')};rows.push(row);return row;}
   const full=await read('full public GET');
   await read('If-None-Match preflight',{headers:{'If-None-Match':full.etag}});
   await read('If-Match precedence preflight',{headers:{'If-Match':'"wrong"','If-None-Match':full.etag}});
   const range=await read('identity byte range',{headers:{Range:'bytes=3-39'}});
   await read('If-Range preflight',{headers:{Range:'bytes=3-39','If-Range':range.etag}});
   await read('conditional HEAD',{method:'HEAD',headers:{'If-None-Match':full.etag}});
   for(const [label,options] of [['rejected Authorization',{headers:{Authorization:'test-only'}}],['rejected POST',{method:'POST',headers:{'If-Match':'*'}}]]){
    try{const r=await fetch(url,{cache:'no-store',credentials:'omit',...options});rows.push({label,blocked:false,status:r.status});}catch(e){rows.push({label,blocked:true,error:e.name});}
   }
   return rows;
  }''',origin)
  result['network']=wire
  checks=result['checks']
  assert [r['status'] for r in checks[:6]]==[200,304,412,206,206,304],checks
  assert all(r['type']=='cors' for r in checks[:6]),checks
  assert checks[0]['etag'] and checks[3]['etag'] and checks[3]['digest'],checks
  assert checks[3]['bytes']==37 and checks[4]['bytes']==37,checks
  assert all(r['blocked'] for r in checks[6:]),checks
  preflights=[r for r in wire if r['method']=='OPTIONS'];assert preflights,'no real browser preflights observed'
  result['preflight_count']=len(preflights);result['pass']=True
  browser.close()
except Exception as e:result['pass']=False;result['error']=repr(e);raise
finally:
 server.shutdown()
 if len(sys.argv)>2:Path(sys.argv[2]).write_text(json.dumps(result,ensure_ascii=False,indent=2))
 print(json.dumps(result,ensure_ascii=False))
