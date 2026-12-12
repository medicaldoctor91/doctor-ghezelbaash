"""Browser regression for compiled dist; no production network is allowed.

Build first with the documented ARCHIVE_SOURCE_COMMIT pin. Install the test
prerequisite with `python -m pip install playwright` and either install Google
Chrome (`python -m playwright install chrome`) or use a media-capable system Chromium.
Run `python tests/reader-browser-regression.py --dist dist`; optional
`--report /tmp/reader-browser-results.json` writes the detailed evidence.
PLAYWRIGHT_CHROMIUM_EXECUTABLE selects an explicit browser executable.
"""
import argparse,asyncio,hashlib,json,mimetypes,os,re,shutil
from pathlib import Path
from html.parser import HTMLParser
from urllib.parse import urlsplit,unquote
from playwright.async_api import async_playwright

ROOT=Path(__file__).resolve().parents[1]
parser=argparse.ArgumentParser(description=__doc__)
parser.add_argument('--dist',type=Path,default=ROOT/'dist')
parser.add_argument('--report',type=Path)
args=parser.parse_args()
DIST=args.dist.resolve()
OUT=args.report
if not (DIST/'botox.html').is_file():
    parser.error('Build dist before running this browser regression')
BASE='https://www.ghezelbaash.ir'
GUIDE=re.compile(r'/assets/guide\.[a-f0-9]{12}\.json$')
MANIFEST=re.compile(r'/assets/guide-search\.[a-f0-9]{12}\.json$')

HOME_PROFILE_ID = 'homepage-profile-jsonld'
HOME_SCRIPT_TYPES = {HOME_PROFILE_ID: 'application/ld+json'}


class HomeDocument(HTMLParser):
    def __init__(self, html):
        super().__init__()
        self.placeholder = None
        self.in_head = False
        self.script = None
        self.scripts = []
        self.payloads = {}
        self.feed(html)
        self.close()

    def handle_starttag(self, tag, attrs):
        values = dict(attrs)
        if tag == 'head':
            self.in_head = True
        if tag == 'input' and values.get('id') == 'guide-search-input':
            self.placeholder = values.get('placeholder')
        if tag == 'script' and (values.get('type') == 'application/ld+json'
                                or values.get('id') in (*HOME_SCRIPT_TYPES, 'canonical-entity-graph')):
            self.script = (values.get('id'), values.get('type'), self.in_head, [])

    def handle_data(self, data):
        if self.script is not None:
            self.script[3].append(data)

    def handle_endtag(self, tag):
        if tag == 'head':
            self.in_head = False
        if tag != 'script' or self.script is None:
            return
        script_id, script_type, in_head, chunks = self.script
        assert script_id not in self.payloads, f'Duplicate Home script: {script_id}'
        payload = ''.join(chunks)
        self.payloads[script_id] = payload
        self.scripts.append({
            'id': script_id, 'type': script_type, 'inHead': in_head,
            'sha256': hashlib.sha256(payload.encode('utf-8')).hexdigest(),
        })
        self.script = None


home_document = HomeDocument((DIST/'index.html').read_text(encoding='utf-8'))
assert home_document.placeholder, 'Built homepage must declare its Search placeholder'
assert {script['id']: script['type'] for script in home_document.scripts} == HOME_SCRIPT_TYPES
assert all(script['inHead'] for script in home_document.scripts)
profile_document = json.loads(home_document.payloads[HOME_PROFILE_ID])
assert profile_document['@type'] == 'ProfilePage'
assert profile_document['mainEntity']['@type'] == 'Person'
assert profile_document['mainEntity']['@id'] == BASE + '/#saeed-ghezelbash'


async def check_home_scripts(page):
    scripts = await page.evaluate('''async () => Promise.all([
        ...document.querySelectorAll('script[type="application/ld+json"],script#homepage-profile-jsonld,script#canonical-entity-graph')
    ].map(async node => {
        const digest = await crypto.subtle.digest('SHA-256', new TextEncoder().encode(node.textContent));
        return {id: node.id, type: node.type, inHead: node.parentElement === document.head,
            sha256: Array.from(new Uint8Array(digest), byte => byte.toString(16).padStart(2, '0')).join('')};
    }))''')
    assert scripts == home_document.scripts, {'expected': home_document.scripts, 'actual': scripts}
    return {script['id']: script['sha256'] for script in scripts}

async def fixture(browser, *, delay=0, fail_guide=False, fail_home_fetch=False, fail_manifest=False,
                  javascript=True, responses=None):
    context=await browser.new_context(viewport={'width':390,'height':844},java_script_enabled=javascript)
    state={'requests':[],'errors':[],'failGuide':fail_guide,'failHomeFetch':fail_home_fetch,'failManifest':fail_manifest,
           'unexpectedRequests':[],'delays':{},'failPaths':[],'corruptPaths':[],'appendLinefeedPaths':[]}
    page=await context.new_page()
    page.on('pageerror',lambda e:state['errors'].append(str(e)))
    async def route(request_route):
        request=request_route.request;parsed=urlsplit(request.url)
        state['requests'].append({'path':parsed.path,'type':request.resource_type,'range':request.headers.get('range')})
        if parsed.netloc!='www.ghezelbaash.ir':
            state['unexpectedRequests'].append(request.url)
            await request_route.abort();return
        if MANIFEST.search(parsed.path):
            if delay:await asyncio.sleep(delay)
            if state['failManifest']:
                await request_route.fulfill(status=503,body='Fixture manifest unavailable');return
        if GUIDE.search(parsed.path):
            if state['failGuide']:
                await request_route.fulfill(status=503,body='Fixture Guide unavailable');return
        if parsed.path=='/' and request.resource_type!='document' and state['failHomeFetch']:
            await request_route.fulfill(status=503,body='Fixture Home fallback unavailable');return
        if responses and parsed.path in responses:
            body, mime=responses[parsed.path]
            await request_route.fulfill(status=200,body=body,content_type=mime);return
        rel=unquote(parsed.path).lstrip('/')
        file=DIST/rel if rel else DIST/'index.html'
        if not file.is_file() and not Path(rel).suffix:file=DIST/(rel+'.html')
        if not file.is_file():
            await request_route.fulfill(status=404,body='Fixture missing '+parsed.path);return
        if parsed.path in state['delays']:await asyncio.sleep(state['delays'][parsed.path])
        if parsed.path in state['failPaths'] and request.resource_type!='document':
            await request_route.fulfill(status=503,body='Fixture focused navigation unavailable');return
        mime={'.js':'text/javascript','.json':'application/json','.vtt':'text/vtt'}.get(file.suffix,mimetypes.guess_type(file.name)[0] or 'application/octet-stream')
        body=file.read_bytes()
        if parsed.path in state['appendLinefeedPaths']:
            body += b'\n'
        if parsed.path in state['corruptPaths'] and request.resource_type!='document':
            body=re.sub(rb'(<meta name="guide-source-signature" content=")[a-f0-9]{64}',rb'\g<1>'+b'0'*64,body)
        byte_range=request.headers.get('range')
        if byte_range and file.suffix in ('.mp4','.webm'):
            match=re.fullmatch(r'bytes=(\d+)-(\d*)',byte_range)
            if match:
                start=int(match[1]);end=min(int(match[2]) if match[2] else len(body)-1,len(body)-1)
                if start<=end:
                    await request_route.fulfill(status=206,body=body[start:end+1],content_type=mime,
                        headers={'Accept-Ranges':'bytes','Content-Range':f'bytes {start}-{end}/{len(body)}'})
                    return
        await request_route.fulfill(status=200,body=body,content_type=mime)
    await page.route('**/*',route)
    return context,page,state

async def ready(page,path):
    await page.goto(BASE+path,wait_until='domcontentloaded')
    await page.locator('#guide-search[data-mounted="true"]').wait_for()

def guide_count(state):return sum(bool(GUIDE.search(x['path'])) for x in state['requests'])
def manifest_count(state):return sum(bool(MANIFEST.search(x['path'])) for x in state['requests'])

async def follow(page,path):
    await page.evaluate('(path)=>{const a=document.createElement("a");a.href=path;document.body.append(a);a.click();a.remove()}',path)

async def committed(page,path):
    await page.wait_for_function('(path)=>new URL(document.querySelector("link[rel=canonical]").href).pathname===path',arg=path)

async def check_quick_actions(page, lang, direction, labels):
    nav=page.locator('.quick-actions')
    assert await nav.get_attribute('lang')==lang
    assert await nav.get_attribute('dir')==direction
    destinations=['tel:+989308209494','https://ig.me/m/doctor.ghezelbaash','https://www.google.com/maps/dir/']
    for label,destination in zip(labels,destinations):
        link=nav.get_by_role('link',name=label,exact=lang!='fa-IR' or destination==destinations[1])
        assert await link.is_visible(),label
        assert (await link.get_attribute('href')).startswith(destination)

MEDIA_TRACE='''window.fixtureNativeMediaEvents=[];
for(const type of ['loadstart','loadedmetadata','durationchange','loadeddata','canplay','seeking','seeked','suspend','error'])
document.addEventListener(type,event=>{const v=event.target;if(!(v instanceof HTMLVideoElement))return;
fixtureNativeMediaEvents.push({event:type,time:v.currentTime,ready:v.readyState,network:v.networkState,
seeking:v.seeking,source:v.currentSrc,error:v.error?{code:v.error.code,message:v.error.message}:null});
if(fixtureNativeMediaEvents.length>64)fixtureNativeMediaEvents.shift();},true);'''

async def wait_native_video(page,report,state):
    try:
        await page.wait_for_function('(()=>{const v=document.querySelector("main video");return v&&v.readyState>=2&&Math.abs(v.currentTime-5)<.2})()',timeout=15000)
    except Exception as error:
        report['failure']={'name':'native timed video readiness','errorType':type(error).__name__,
            'media':await page.locator('main video').evaluate('''(v)=>({time:v.currentTime,
                readyState:v.readyState,networkState:v.networkState,seeking:v.seeking,
                paused:v.paused,source:v.currentSrc,
                h264:v.canPlayType('video/mp4; codecs="avc1.64001f"'),
                av1:v.canPlayType('video/webm; codecs="av01.0.04M.08, opus"'),
                seekable:Array.from({length:v.seekable.length},(_,i)=>[v.seekable.start(i),v.seekable.end(i)]),
                sources:[...v.querySelectorAll('source')].map(s=>({source:s.src,type:s.type,support:v.canPlayType(s.type)})),
                error:v.error?{code:v.error.code,message:v.error.message}:null})'''),
            'nativeEvents':await page.evaluate('window.fixtureNativeMediaEvents||[]'),
            'mediaRequests':[item for item in state['requests'] if item['type']=='media']}
        report['passed']=len(report['cases'])
        if OUT:
            OUT.parent.mkdir(parents=True,exist_ok=True)
            OUT.write_text(json.dumps(report,ensure_ascii=False,indent=2))
        print(json.dumps({'browser':report['browser'],'failure':report['failure']},ensure_ascii=False),flush=True)
        raise

async def main():
    result={'fixture':'Real compiled dist HTML/assets served by Playwright interception at canonical HTTPS origin; no production fetch/write; no claims of new delivery-header validation','cases':[]}
    async with async_playwright() as p:
        executable=os.environ.get('PLAYWRIGHT_CHROMIUM_EXECUTABLE') or next((path for name in
            ['chromium','chromium-browser','google-chrome','google-chrome-stable'] if (path:=shutil.which(name))),None)
        if not executable:
            raise RuntimeError('Install media-capable Chromium or Google Chrome, or set PLAYWRIGHT_CHROMIUM_EXECUTABLE; native media tests require an installed browser')
        options={'headless':True,'args':['--no-sandbox']}
        options['executable_path']=executable
        browser=await p.chromium.launch(**options)
        probe=await browser.new_page()
        result['browser']={'executable':executable,'version':browser.version,
            'codecs':await probe.evaluate('''(()=>{const v=document.createElement('video');return {
                h264:v.canPlayType('video/mp4; codecs="avc1.64001f"'),
                av1:v.canPlayType('video/webm; codecs="av01.0.04M.08, opus"')}})()''')}
        await probe.close()
        print(json.dumps({'browserRuntime':result['browser']}),flush=True)
        ctx,page,state=await fixture(browser,javascript=False)
        await page.goto(BASE+'/',wait_until='domcontentloaded')
        assert await page.locator('article[data-public-home] .hero-title').is_visible()
        assert await page.locator('.hero-actions [href="tel:+989308209494"]').is_visible()
        assert await page.locator('.home-compare > div > p:visible').count()==3
        assert await page.locator('#home-evidence a[href^="https://pubmed.ncbi.nlm.nih.gov/"]:visible').count()==2
        await page.locator('.home-sections a[href="#home-visit"]').click()
        assert await page.locator('#home-visit address').is_visible()
        await page.locator('#home-visit a[href="/out-of-town-aesthetic-patients-iran"]').click()
        await page.wait_for_url(BASE+'/out-of-town-aesthetic-patients-iran')
        await page.locator('[data-guide-expand]').click()
        await page.wait_for_url(BASE+'/#aesthetic-medicine-table-of-contents')
        assert await page.locator('.home-directory a').count()==71
        assert guide_count(state)==manifest_count(state)==0 and not state['unexpectedRequests']
        result['cases'].append({'name':'JavaScript-off identity, appointment, comparisons, research, travel and native directory fallback'})
        await ctx.close()

        for width,height in [(320,700),(390,844),(768,1024),(1440,900)]:
            ctx,page,state=await fixture(browser)
            await page.set_viewport_size({'width':width,'height':height})
            await ready(page,'/')
            await page.evaluate('document.fonts.ready')
            await page.locator('#guide-search-input').fill('فیلر')
            first=page.locator('#guide-search-results a').first
            await first.wait_for()
            # Visibility alone does not detect a result obscured by fixed actions.
            hit=await first.evaluate('''node=>{
                const rect=node.getBoundingClientRect();
                const topmost=document.elementFromPoint(rect.x+rect.width/2,rect.y+rect.height/2);
                return {usable:rect.top>=0&&rect.bottom<=innerHeight&&node.contains(topmost),
                    top:Math.round(rect.top),bottom:Math.round(rect.bottom),url:node.href};
            }''')
            assert hit['usable'],(width,hit)
            await first.click()
            await page.wait_for_url(hit['url'])
            await committed(page,urlsplit(hit['url']).path)
            assert guide_count(state)==0 and manifest_count(state)==1 and not state['errors'] and not state['unexpectedRequests']
            result['cases'].append({'name':'Home search first hit is unobstructed and clickable','width':width,'height':height,**hit})
            await ctx.close()

        ctx,page,state=await fixture(browser);await ready(page,'/')
        for anchor in ['hero-physician-identity-disclosure','dr-saeed-ghezelbash-aesthetic-clinic-kermanshah']:
            await page.evaluate('id=>location.hash=id',anchor)
            await page.locator('#'+anchor+'[open]').wait_for(timeout=4000)
        assert guide_count(state)==manifest_count(state)==0
        await page.evaluate('location.hash="botox"')
        await committed(page,'/botox')
        assert guide_count(state)==0 and manifest_count(state)==1
        assert not state['errors'] and not state['unexpectedRequests']
        result['cases'].append({'name':'native hash changes open cited details and route a historical topic to its owner'})
        await ctx.close()

        ctx,page,state=await fixture(browser);await ready(page,'/#home-care')
        await page.locator('[data-guide-expand]').click()
        assert await page.evaluate('window.completeGuideReady') is True
        assert page.url==BASE+'/' and await page.locator('main #botox').count()==1
        await page.locator('[data-guide-return]').click()
        await page.wait_for_url(BASE+'/#home-care')
        assert await page.locator('[data-public-home] #home-care').is_visible()
        await page.locator('[data-guide-expand]').click()
        assert await page.evaluate('window.completeGuideReady') is True
        await follow(page,'/#aesthetic-medicine-table-of-contents')
        await page.wait_for_url(BASE+'/#aesthetic-medicine-table-of-contents')
        assert await page.evaluate('window.guideReaderState().readerMode')=='expanded'
        await follow(page,'/#botox');await committed(page,'/botox')
        assert await page.locator('main article #botox').count()==1
        assert await page.evaluate('window.guideReaderState().readerMode')=='expanded'
        await page.go_back();await committed(page,'/')
        assert await page.locator('main #botox').count()==1
        assert guide_count(state)==manifest_count(state)==1 and not state['errors'] and not state['unexpectedRequests']
        result['cases'].append({'name':'home-only hash survives mode changes, expanded fragments preserve the right owner and Back state'})
        await ctx.close()

        ctx,page,state=await fixture(browser);await ready(page,'/?video=subcision-technique&t=5')
        await committed(page,'/video-saeed-ghezelbash-subcision-technique')
        assert page.url==BASE+'/video-saeed-ghezelbash-subcision-technique?t=5'
        await page.wait_for_function('Math.abs(document.querySelector("main video").currentTime-5)<0.1')
        assert guide_count(state)==0 and not state['errors'] and not state['unexpectedRequests']
        result['cases'].append({'name':'legacy home video query resolves to the standalone player at five seconds without the corpus'})
        await ctx.close()

        ctx,page,state=await fixture(browser)
        await ready(page,'/botox');before=await page.locator('*').count()
        await page.wait_for_timeout(3000)
        case={'name':'focused idle retains independent content','guideRequests':guide_count(state),'nodesBefore':before,'nodesAfter':await page.locator('*').count(),'expanded':await page.locator('[data-guide-reader]').count(),'searchVisible':await page.locator('#guide-search-input').is_visible(),'h1':await page.locator('main h1').text_content()}
        assert case['guideRequests']==0 and case['expanded']==0 and case['searchVisible']
        assert case['nodesAfter']<1500 and not state['errors'],state['errors']
        assert not state['unexpectedRequests'],state['unexpectedRequests']
        await page.evaluate('scrollTo(0,500)');await page.wait_for_timeout(900)
        scroll=await page.evaluate('history.state?.__completeGuideScroll')
        assert scroll and scroll['y']>0,scroll
        case['focusedHistoryPosition']=scroll;result['cases'].append(case)
        headings=await page.locator('main h2[id],main h3[id],main h4[id]').evaluate_all('(nodes)=>nodes.map(n=>n.id)')
        await ready(page,'/botox#'+headings[0]);await page.wait_for_timeout(900)
        target=await page.locator('[id="'+headings[0]+'"]').evaluate('(n)=>({top:n.getBoundingClientRect().top,bottom:n.getBoundingClientRect().bottom})')
        assert guide_count(state)==0 and target['bottom']>0 and target['top']<844,target
        result['cases'].append({'name':'fresh same-document fragment stays focused','fragment':headings[0],'rect':target,'guideRequests':guide_count(state)})
        await ctx.close()

        ctx,page,state=await fixture(browser,delay=2)
        await ready(page,'/botox')
        await page.locator('#guide-search-input').focus()
        await page.locator('#guide-search-input').fill('ب')
        await page.wait_for_timeout(100)
        assert manifest_count(state)==0 and guide_count(state)==0
        await page.locator('#guide-search-input').dispatch_event('compositionstart')
        await page.locator('#guide-search-input').fill('بوتاکس')
        await page.wait_for_timeout(100)
        assert manifest_count(state)==0
        await page.locator('#guide-search-input').dispatch_event('compositionend')
        await page.locator('#guide-search-input').fill('بوتاکس')
        await page.locator('#guide-search-input').fill('فیلر')
        loading=await page.locator('#guide-search-status').text_content()
        assert await page.locator('#guide-search-results').is_hidden()
        assert await page.locator('#guide-search').get_attribute('aria-busy')=='true'
        await page.wait_for_function('document.querySelectorAll("#guide-search-results a").length>1')
        case={'name':'IME and short query stay idle; latest early query survives delayed manifest','loadingStatus':loading,'query':await page.locator('#guide-search-input').input_value(),'results':await page.locator('#guide-search-results a').count(),'status':await page.locator('#guide-search-status').text_content(),'guideRequests':guide_count(state),'manifestRequests':manifest_count(state),'expanded':await page.locator('[data-guide-reader]').count(),'errors':state['errors']}
        assert case['query']=='فیلر' and case['results']>1 and case['guideRequests']==0 and case['manifestRequests']==1 and case['expanded']==0 and not case['errors']
        assert 'فیلر' in await page.locator('#guide-search-results').text_content()
        assert await page.locator('#guide-search').get_attribute('aria-busy') is None
        result['cases'].append(case);await ctx.close()

        # Loading the shared index must preserve a later dismissal or cleared
        # query. A fresh focus/input intent can reuse that completed index.
        for dismissal in ['blur','escape','outside-pointer','clear-query']:
            ctx,page,state=await fixture(browser,delay=1.2);await ready(page,'/botox')
            search_input=page.locator('#guide-search-input')
            await search_input.fill('فیلر')
            await page.wait_for_function('document.querySelector("#guide-search").getAttribute("aria-busy")==="true"')
            if dismissal=='blur':await search_input.evaluate('(n)=>n.blur()')
            elif dismissal=='escape':await search_input.press('Escape')
            elif dismissal=='outside-pointer':await page.locator('main h1').dispatch_event('pointerdown')
            else:await search_input.fill('')
            await page.wait_for_timeout(50)
            dismissed_status=await page.locator('#guide-search-status').text_content()
            assert await page.locator('#guide-search-results').is_hidden()
            await page.wait_for_function('document.querySelector("#guide-search").getAttribute("aria-busy")===null')
            assert await page.locator('#guide-search-results').is_hidden(),dismissal
            if dismissal in ['escape','clear-query']:
                assert await search_input.input_value()==''
                assert await page.locator('#guide-search-status').text_content()==dismissed_status
                assert await page.locator('#guide-search-results a').count()==0
            else:
                assert await search_input.input_value()=='فیلر'
                await search_input.evaluate('(n)=>n.blur()');await search_input.focus()
                assert await page.locator('#guide-search-results').is_visible()
            await search_input.fill('فیلر لب')
            assert await page.locator('#guide-search-results').is_visible()
            assert await page.locator('#guide-search-results a').count()>0
            assert manifest_count(state)==1 and guide_count(state)==0
            result['cases'].append({'name':'pending Search preserves '+dismissal+' and fresh intent reuses index','manifestRequests':manifest_count(state),'errors':state['errors']})
            assert not state['errors'] and not state['unexpectedRequests'];await ctx.close()

        ctx,page,state=await fixture(browser,fail_guide=True,fail_home_fetch=True,fail_manifest=True)
        await ready(page,'/botox');await page.locator('#guide-search-input').fill('فیلر')
        await page.wait_for_function('document.querySelector("#guide-search-status").textContent.includes("انجام نشد")')
        error_status=await page.locator('#guide-search-status').text_content()
        assert await page.locator('#guide-search-status').evaluate('(n)=>n.getBoundingClientRect().height>16 && getComputedStyle(n).clip==="auto"')
        assert await page.locator('#guide-search-results').is_hidden()
        assert await page.locator('[data-guide-reader]').count()==0
        state['failManifest']=False
        await page.locator('#guide-search-input').fill('فیلر لب')
        await page.wait_for_function('document.querySelectorAll("#guide-search-results a").length>0')
        assert await page.locator('#guide-search[data-search-error]').count()==0
        assert await page.locator('#guide-search-input').input_value()=='فیلر لب'
        result['cases'].append({'name':'failure is explicit and typing retries latest query','errorStatus':error_status,'query':await page.locator('#guide-search-input').input_value(),'results':await page.locator('#guide-search-results a').count(),'guideRequests':guide_count(state),'errors':state['errors']})
        assert not state['unexpectedRequests'],state['unexpectedRequests']
        assert guide_count(state)==0 and manifest_count(state)==2
        # An explicitly requested full-reader failure cannot disable Search or
        # focused native links, because neither shares the Guide promise.
        await page.locator('[data-guide-expand]').click()
        assert await page.evaluate('window.completeGuideReady') is False
        await page.locator('a[href="/upper-face-botox"]:visible').first.click()
        await page.wait_for_url(BASE+'/upper-face-botox')
        await page.wait_for_function('document.querySelector("link[rel=canonical]").href.endsWith("/upper-face-botox")')
        assert await page.locator('#guide-search-input').input_value()=='فیلر لب'
        assert await page.locator('[data-guide-reader]').count()==0
        result['cases'].append({'name':'Guide failure leaves Search query and focused navigation working','guideRequests':guide_count(state),'manifestRequests':manifest_count(state)})
        assert not state['errors'];await ctx.close()

        ctx,page,state=await fixture(browser)
        await ready(page,'/botox');await page.evaluate('window.fixtureSession="preserved"')
        state['delays']['/upper-face-botox']=.8
        await follow(page,'/upper-face-botox');await page.wait_for_timeout(150)
        assert page.url==BASE+'/botox',page.url
        assert (await page.locator('link[rel="canonical"]').get_attribute('href')).endswith('/botox')
        await committed(page,'/upper-face-botox')
        assert await page.evaluate('window.fixtureSession')=='preserved'
        await follow(page,'/botox');await committed(page,'/botox')
        state['delays']['/filler']=.7
        await follow(page,'/filler');await page.wait_for_timeout(80)
        await follow(page,'/thread-lift');await committed(page,'/thread-lift')
        await page.wait_for_timeout(850)
        assert page.url==BASE+'/thread-lift'
        assert (await page.locator('link[rel="canonical"]').get_attribute('href')).endswith('/thread-lift')
        assert await page.evaluate('window.fixtureSession')=='preserved'
        assert guide_count(state)==0
        result['cases'].append({'name':'validate destination before push and stale response cannot overwrite later destination','url':page.url,'guideRequests':guide_count(state),'errors':state['errors']})
        assert not state['errors'] and not state['unexpectedRequests'];await ctx.close()

        for corrupt in [False,True]:
            ctx,page,state=await fixture(browser);await ready(page,'/botox')
            await page.evaluate('window.fixtureSession="old-document"')
            state['corruptPaths' if corrupt else 'failPaths'].append('/upper-face-botox')
            await follow(page,'/upper-face-botox')
            await page.wait_for_url(BASE+'/upper-face-botox');await committed(page,'/upper-face-botox')
            assert await page.evaluate('window.fixtureSession') is None
            assert guide_count(state)==0
            result['cases'].append({'name':'signature mismatch uses native destination' if corrupt else 'failed focused fetch uses native destination','url':page.url,'errors':state['errors']})
            assert not state['errors'] and not state['unexpectedRequests'];await ctx.close()

        ctx,page,state=await fixture(browser);await ready(page,'/botox')
        await page.locator('#guide-search-input').fill('فیلر لب')
        await page.wait_for_function('document.querySelectorAll("#guide-search-results a").length>0')
        await page.locator('[data-guide-expand]').click()
        assert await page.evaluate('window.completeGuideReady') is True
        assert await page.locator('[data-guide-reader]').count()==1
        assert await page.locator('[data-guide-return]:visible').count()==1
        assert await page.evaluate('new Set([...document.querySelectorAll("[id]")].map(n=>n.id)).size===document.querySelectorAll("[id]").length')
        assert await page.evaluate('history.state.__completeGuideMode')=='expanded'
        await follow(page,'/upper-face-botox');await committed(page,'/upper-face-botox')
        assert await page.locator('[data-guide-reader]').count()==1
        await page.locator('[data-guide-return]').click()
        assert await page.locator('[data-guide-reader]').count()==0
        assert await page.evaluate('history.state.__completeGuideMode')=='focused'
        assert await page.locator('#guide-search-input').input_value()=='فیلر لب'
        await page.go_back();await committed(page,'/botox')
        await page.wait_for_selector('[data-guide-reader]')
        assert await page.locator('#guide-search').count()==1 and await page.locator('main h1').count()==1
        assert guide_count(state)==1 and manifest_count(state)==1
        result['cases'].append({'name':'explicit expand-return and Back restore selected mode with one search/player tree','guideRequests':guide_count(state),'manifestRequests':manifest_count(state),'errors':state['errors']})
        assert not state['errors'] and not state['unexpectedRequests'];await ctx.close()

        ctx,page,state=await fixture(browser);await ready(page,'/botox')
        # This historical hash is owned by a different independent article.
        await follow(page,'/botox#duck-lips-from-filler-overcorrection')
        await committed(page,'/facial-filler-by-anatomic-area-and-cause')
        assert await page.locator('#duck-lips-from-filler-overcorrection').count()==1
        assert guide_count(state)==0 and manifest_count(state)==1
        await ready(page,'/botox#duck-lips-from-filler-overcorrection')
        await committed(page,'/facial-filler-by-anatomic-area-and-cause')
        assert page.url.endswith('#duck-lips-from-filler-overcorrection')
        await ready(page,'/botox#fixture-unknown-anchor')
        await page.wait_for_timeout(250)
        assert page.url==BASE+'/botox#fixture-unknown-anchor'
        assert guide_count(state)==0
        result['cases'].append({'name':'clicked and initial cross-owner hashes resolve; unknown hash retains native focused URL','guideRequests':guide_count(state),'manifestRequests':manifest_count(state),'errors':state['errors']})
        assert not state['errors'] and not state['unexpectedRequests'];await ctx.close()

        ctx,page,state=await fixture(browser);await ready(page,'/botox')
        await page.locator('[data-guide-expand]').click()
        assert await page.evaluate('window.completeGuideReady') is True
        assert await page.locator('[data-guide-context] #duck-lips-from-filler-overcorrection').count()==1
        await follow(page,'/botox#duck-lips-from-filler-overcorrection')
        await committed(page,'/facial-filler-by-anatomic-area-and-cause')
        assert page.url==BASE+'/facial-filler-by-anatomic-area-and-cause#duck-lips-from-filler-overcorrection'
        assert await page.locator('main article #duck-lips-from-filler-overcorrection').count()==1
        assert await page.locator('[data-guide-reader]').count()==1
        assert await page.evaluate('window.guideReaderState().readerMode')=='expanded'
        assert guide_count(state)==1 and manifest_count(state)==1
        result['cases'].append({'name':'expanded context resolves cross-owner hash to public owner and retains mode','guideRequests':guide_count(state),'manifestRequests':manifest_count(state),'errors':state['errors']})
        assert not state['errors'] and not state['unexpectedRequests'];await ctx.close()

        for path in ['/botox','/aesthetic-guide-en']:
            ctx,page,state=await fixture(browser);await ready(page,path)
            await page.wait_for_function('Boolean(history.state?.__completeGuideScroll)')
            for mode,current,opposite in [('expanded','expand','return'),('focused','return','expand')]:
                control=page.locator('[data-guide-'+current+']')
                controls=page.locator('[data-guide-mode-controls]')
                await control.focus()
                before=await controls.evaluate('(node)=>node.getBoundingClientRect().top')
                await page.keyboard.press('Enter')
                await page.wait_for_function('(mode)=>document.documentElement.dataset.readerMode===mode',arg=mode)
                assert await page.locator('[data-guide-'+opposite+']').evaluate('(node)=>node===document.activeElement'),(path,mode)
                await page.wait_for_function('''before=>Math.abs(document.querySelector('[data-guide-mode-controls]')
                    .getBoundingClientRect().top-before)<24''',arg=before,timeout=5000)
                await page.keyboard.press('Tab')
                active=await page.evaluate('''() => ({tag:document.activeElement.tagName,
                    insideReader:Boolean(document.activeElement.closest('main, [data-guide-context]')),
                    href:document.activeElement.getAttribute('href')})''')
                assert active['insideReader'],(path,mode,active)
            result['cases'].append({'name':'Enter and Tab retain focus in the reader in both modes','path':path,'errors':state['errors']})
            assert not state['errors'] and not state['unexpectedRequests'];await ctx.close()

        # A newer mode selection cancels a pending topic intent. Cancellation
        # must not be misclassified as network failure and native-navigate later.
        for mode in ['expand','return']:
            ctx,page,state=await fixture(browser);await ready(page,'/botox')
            await page.evaluate('window.fixtureSession="mode-wins"')
            if mode=='return':
                await page.locator('[data-guide-expand]').click()
                assert await page.evaluate('window.completeGuideReady') is True
            state['delays']['/upper-face-botox']=.8
            await follow(page,'/upper-face-botox');await page.wait_for_timeout(100)
            await page.locator('[data-guide-'+mode+']').click()
            if mode=='expand':assert await page.evaluate('window.completeGuideReady') is True
            await page.wait_for_timeout(950)
            assert page.url==BASE+'/botox'
            assert await page.evaluate('window.fixtureSession')=='mode-wins'
            assert await page.locator('[data-guide-reader]').count()==(1 if mode=='expand' else 0)
            # The superseding mode owns a new scroll-pause generation. Once it
            # settles, later scroll and pagehide must save this reading point.
            await page.evaluate('scrollTo(0,700)');await page.wait_for_timeout(1000)
            saved=await page.evaluate('({y:scrollY,history:history.state.__completeGuideScroll?.y})')
            assert abs(saved['y']-saved['history'])<2,saved
            await page.goto(BASE+'/filler',wait_until='domcontentloaded')
            await page.locator('#guide-search[data-mounted="true"]').wait_for()
            await page.go_back(wait_until='domcontentloaded');await committed(page,'/botox')
            await page.wait_for_function('(mode)=>document.documentElement.dataset.readerMode===mode',arg='expanded' if mode=='expand' else 'focused')
            await page.wait_for_timeout(1000)
            restored=await page.evaluate('scrollY')
            assert abs(saved['y']-restored)<80,{'saved':saved,'restored':restored}
            result['cases'].append({'name':'newer '+mode+' mode supersedes pending topic and resumes scroll history','url':page.url,'saved':saved,'restored':restored,'errors':state['errors']})
            assert not state['errors'] and not state['unexpectedRequests'];await ctx.close()

        # An older mode request settling must not resume the newer navigation's
        # pause. Its old article position cannot overwrite the pending entry.
        ctx,page,state=await fixture(browser);await ready(page,'/botox')
        guide_path='/assets/'+next((DIST/'assets').glob('guide.*.json')).name
        state['delays'][guide_path]=.6;state['delays']['/upper-face-botox']=1.8
        await page.evaluate('window.fixtureSession="pause-owner"')
        await page.locator('[data-guide-expand]').click()
        await follow(page,'/upper-face-botox');await page.wait_for_timeout(750)
        assert await page.evaluate('window.completeGuideReady') is False
        paused_position=await page.evaluate('history.state.__completeGuideScroll.y')
        await page.evaluate('scrollTo(0,700)');await page.wait_for_timeout(650)
        assert page.url==BASE+'/botox'
        assert await page.evaluate('history.state.__completeGuideScroll.y')==paused_position
        await committed(page,'/upper-face-botox');await page.wait_for_timeout(400)
        assert await page.evaluate('window.fixtureSession')=='pause-owner'
        assert await page.evaluate('Math.abs(scrollY-history.state.__completeGuideScroll.y)<2')
        result['cases'].append({'name':'stale expansion completion cannot resume a newer navigation scroll pause','errors':state['errors']})
        assert not state['errors'] and not state['unexpectedRequests'];await ctx.close()

        # Share the full-source download, but never reuse an invalidated page's
        # expansion transaction for the next focused page.
        ctx,page,state=await fixture(browser);await ready(page,'/botox')
        guide_path='/assets/'+next((DIST/'assets').glob('guide.*.json')).name
        state['delays'][guide_path]=1.5
        await page.locator('[data-guide-expand]').click()
        await follow(page,'/upper-face-botox');await committed(page,'/upper-face-botox')
        await page.locator('[data-guide-expand]').click()
        assert await page.evaluate('window.completeGuideReady') is True
        assert await page.locator('[data-guide-reader]').count()==1
        assert await page.locator('main article').get_attribute('aria-busy') is None
        assert guide_count(state)==1
        result['cases'].append({'name':'expansion after route change shares source request but commits newest page','url':page.url,'guideRequests':guide_count(state),'errors':state['errors']})
        assert not state['errors'] and not state['unexpectedRequests'];await ctx.close()

        # An expanded localized entry must return to the public article, never the full source.
        ctx,page,state=await fixture(browser);await ready(page,'/aesthetic-guide-en')
        await page.locator('[data-guide-expand]').click()
        assert await page.evaluate('window.completeGuideReady') is True
        await follow(page,'/');await committed(page,'/')
        restored_home_scripts = await check_home_scripts(page)
        assert await page.locator('article[data-public-home]').count()==1
        assert await page.locator('main video,[data-guide-reader]').count()==0
        assert await page.evaluate('window.guideReaderState().readerMode')=='focused'
        assert not any('guide-meta.' in req['path'] or req['path']=='/graph.jsonld' for req in state['requests'])
        assert await page.locator('html').get_attribute('lang')=='fa-IR'
        assert await page.locator('meta[name="guide-search-resource"]').count()==1
        assert MANIFEST.search(await page.locator('meta[name="guide-search-resource"]').get_attribute('content'))
        assert await page.locator('#guide-search').get_attribute('lang')=='fa-IR'
        assert await page.locator('#guide-search-input').get_attribute('placeholder')==home_document.placeholder
        await check_quick_actions(page,'fa-IR','rtl',('تماس','چت با دکتر قزلباش','مسیریابی'))
        await page.keyboard.press('Control+k')
        assert await page.locator('#guide-search-input').evaluate('(n)=>n===document.activeElement')
        await page.locator('#guide-search-input').fill('filler')
        await page.wait_for_function('document.querySelectorAll("#guide-search-results a").length>0')
        assert await page.locator('#guide-search-results .guide-search__result-title[lang="en"][dir="auto"]').count()>0
        await page.locator('#guide-search-input').press('Escape')
        assert await page.locator('#guide-search-input').input_value()==''
        assert await page.locator('#guide-search-results').is_hidden()
        result['cases'].append({'name':'public Home restores Search locale and exact active profile',
                                'homeScriptSHA256':restored_home_scripts,
                                'guideRequests':guide_count(state),'errors':state['errors']})
        assert not state['errors'] and not state['unexpectedRequests'];await ctx.close()

        # The appended newline leaves the JSON data unchanged, but the raw
        # bytes no longer belong to the requested content-addressed pathname.
        guide_file = next((DIST/'assets').glob('guide.*.json'))
        guide_path = '/assets/'+guide_file.name
        guide = json.loads(guide_file.read_bytes())
        assert guide['schemaVersion'] == 2 and set(guide)=={'schemaVersion','sourceSignature','html'}
        assert 'canonical-entity-graph' not in guide['html'] and 'data-public-home' not in guide['html']
        for bad_path in (guide_path, '/assets/'+next((DIST/'assets').glob('guide-search.*.json')).name):
            ctx,page,state=await fixture(browser)
            await ready(page,'/botox')
            await page.evaluate('window.fixtureSession="focused-document"')
            state['appendLinefeedPaths'].append(bad_path)
            if bad_path == guide_path:
                await page.locator('[data-guide-expand]').click()
                assert await page.evaluate('window.completeGuideReady') is False
                assert await page.locator('[data-guide-expand-status]').text_content()
                assert await page.evaluate('window.guideReaderState().fullSourceStatus')=='error'
                assert await page.locator('[data-guide-reader]').count()==0
                state['appendLinefeedPaths'].clear()
                await page.locator('[data-guide-expand]').click()
                assert await page.evaluate('window.completeGuideReady') is True
            else:
                await page.locator('#guide-search-input').fill('فیلر')
                await page.wait_for_function('document.querySelector("#guide-search-status").textContent.includes("انجام نشد")')
                assert guide_count(state)==0
            assert not any(r['path']=='/' for r in state['requests']), 'No fallback to / for either index or corpus'
            await follow(page,'/');await committed(page,'/')
            assert await page.evaluate('window.fixtureSession') == 'focused-document'
            await check_home_scripts(page)
            assert not state['errors'] and not state['unexpectedRequests']
            result['cases'].append({'name':'corrupt content-addressed resource fails safely', 'path':bad_path})
            await ctx.close()

        # Even a correctly content-addressed file must be the signed full article.
        focused_html=(DIST/'botox.html').read_bytes()
        short_body=(DIST/'index.html').read_text()
        short_article=short_body[short_body.index('<article '):short_body.index('</article>')+10]
        for kind, mutation in [('wrong article',{**guide,'html':short_article}),('old protocol',{**guide,'schemaVersion':1})]:
            raw=json.dumps(mutation,ensure_ascii=False,separators=(',',':')).encode()
            path='/assets/guide.'+hashlib.sha256(raw).hexdigest()[:12]+'.json'
            ctx,page,state=await fixture(browser,responses={
                '/botox':(focused_html.replace(guide_path.encode(),path.encode()),'text/html'),
                path:(raw,'application/json')})
            await ready(page,'/botox')
            await page.locator('[data-guide-expand]').click()
            assert await page.evaluate('window.completeGuideReady') is False
            assert not any(r['path']=='/' for r in state['requests'])
            assert await page.locator('main h1').count()==1 and not state['errors']
            result['cases'].append({'name':'reader refuses '+kind+' without Home fallback'})
            await ctx.close()

        ctx,page,state=await fixture(browser);await ready(page,'/')
        await page.wait_for_timeout(1200)
        assert guide_count(state)==manifest_count(state)==0
        assert await page.locator('article[data-public-home]').count()==1
        assert not any('guide-meta.' in r['path'] or r['path']=='/graph.jsonld' for r in state['requests'])
        direct_home_scripts = await check_home_scripts(page)
        assert await page.evaluate('window.guideReaderState().fullSourceStatus')=='idle'
        assert await page.evaluate('window.guideReaderState().readerMode')=='focused'
        await follow(page,'/botox');await committed(page,'/botox')
        assert await page.locator('script#homepage-profile-jsonld,script#canonical-entity-graph').count()==0
        assert await page.locator('[data-guide-reader]').count()==0
        assert await page.evaluate('window.guideReaderState().readerMode')=='focused'
        assert guide_count(state)==0
        result['cases'].append({'name':'direct Home has one profile and no corpus request, topic has independent schema',
                                'homeScriptSHA256':direct_home_scripts,'errors':state['errors']})
        assert not state['errors'] and not state['unexpectedRequests'];await ctx.close()

        ctx,page,state=await fixture(browser);await ready(page,'/')
        await page.locator('#guide-search-input').fill('فیلر')
        await page.wait_for_function('document.querySelectorAll("#guide-search-results a").length>0')
        assert guide_count(state)==0
        await page.locator('[data-guide-expand]').click()
        assert await page.evaluate('window.completeGuideReady') is True
        assert await page.locator('main article[data-public-home]').count()==0
        assert await page.locator('main #botox,main #filler').count()==2
        assert await page.locator('main h1,#guide-search').count()==2 and guide_count(state)==1
        await check_home_scripts(page)
        await follow(page,'/aesthetic-guide-en');await committed(page,'/aesthetic-guide-en')
        assert await page.locator('[data-guide-reader]').count()==1
        await page.go_back();await committed(page,'/')
        assert await page.locator('main #botox').count()==1
        await page.locator('[data-guide-return]').click()
        await page.locator('[data-public-home]').wait_for()
        assert await page.locator('main #botox, main video').count()==0
        assert await page.locator('#guide-search-input').input_value()=='فیلر'
        await page.go_forward();await committed(page,'/aesthetic-guide-en')
        assert await page.locator('html').get_attribute('dir')=='ltr'
        await page.go_back();await committed(page,'/')
        assert await page.locator('[data-public-home]').count()==1
        assert await page.locator('html').get_attribute('dir')=='rtl'
        await check_home_scripts(page)
        assert guide_count(state)==1 and not state['errors'] and not state['unexpectedRequests']
        result['cases'].append({'name':'home search, explicit full article, English, Back, collapse, Forward and Back'})
        await ctx.close()

        ctx,page,state=await fixture(browser);await ready(page,'/botox')
        await page.locator('main h1').evaluate('(n)=>{n.tabIndex=-1;n.focus({preventScroll:true})}')
        await page.evaluate('scrollTo(0,700)');await page.wait_for_timeout(900)
        old_position=await page.evaluate('({y:scrollY,focus:document.activeElement.id})')
        await follow(page,'/upper-face-botox');await committed(page,'/upper-face-botox')
        await page.wait_for_timeout(350)
        await page.go_back();await committed(page,'/botox');await page.wait_for_timeout(700)
        restored=await page.evaluate('({y:scrollY,focus:document.activeElement.id})')
        assert abs(old_position['y']-restored['y'])<80,{'before':old_position,'after':restored}
        assert old_position['focus']==restored['focus']
        await page.go_forward();await committed(page,'/upper-face-botox')
        assert await page.locator('main h1').count()==1 and guide_count(state)==0
        result['cases'].append({'name':'Back restores saved focused scroll/focus and Forward restores destination','saved':old_position,'restored':restored,'errors':state['errors']})
        assert not state['errors'] and not state['unexpectedRequests'];await ctx.close()

        ctx,page,state=await fixture(browser);await ready(page,'/botox')
        await page.locator('[data-guide-expand]').click()
        assert await page.evaluate('window.completeGuideReady') is True
        await page.evaluate('window.fixtureSession="expanded-first-document"')
        await page.goto(BASE+'/filler',wait_until='domcontentloaded')
        await page.locator('#guide-search[data-mounted="true"]').wait_for()
        await page.go_back(wait_until='domcontentloaded')
        await page.wait_for_function('document.documentElement.dataset.readerMode==="expanded"')
        assert await page.evaluate('performance.getEntriesByType("navigation")[0].type')=='back_forward'
        assert await page.evaluate('window.fixtureSession') is None
        assert await page.locator('[data-guide-reader]').count()==1
        assert await page.locator('main h1').count()==1
        result['cases'].append({'name':'full-document Back restores explicitly selected expanded mode without BFCache','guideRequests':guide_count(state),'errors':state['errors']})
        assert not state['errors'] and not state['unexpectedRequests'];await ctx.close()

        ctx,page,state=await fixture(browser,javascript=False)
        await page.goto(BASE+'/subcision-for-tethered-acne-scars',wait_until='domcontentloaded')
        assert await page.locator('main h1').count()==1
        assert 'انتخاب کاندید از معاینه اسکار' in await page.locator('main article').text_content()
        assert (await page.locator('[data-guide-expand]').get_attribute('href')).startswith('/#')
        native_link=page.locator('main a[href="/acne-scars#acne-scars-vs-post-acne-pigmentation"]').first
        assert await native_link.count()==1
        await native_link.click();await page.wait_for_url(BASE+'/acne-scars#acne-scars-vs-post-acne-pigmentation')
        assert await page.locator('main h1').count()==1 and guide_count(state)==0
        result['cases'].append({'name':'JavaScript-off standalone clinical content and real anchor links work','url':page.url,'errors':state['errors']})
        assert not state['errors'] and not state['unexpectedRequests'];await ctx.close()

        ctx,page,state=await fixture(browser)
        await page.add_init_script(MEDIA_TRACE)
        await ready(page,'/video-saeed-ghezelbash-subcision-technique?t=5')
        await wait_native_video(page,result,state)
        video_state=await page.locator('main video').evaluate('(v)=>({time:v.currentTime,paused:v.paused,focused:v===document.activeElement,source:v.currentSrc})')
        assert video_state['paused'] and video_state['focused']
        await page.locator('main video').press('Space')
        await page.wait_for_function('!document.querySelector("main video").paused')
        await page.evaluate('window.oldFixturePlayer=document.querySelector("main video")')
        await follow(page,'/botox');await committed(page,'/botox')
        assert await page.evaluate('window.oldFixturePlayer.paused')
        assert guide_count(state)==0
        result['cases'].append({'name':'timed watch entry seeks native media without autoplay and navigation pauses old player','video':video_state,'errors':state['errors']})
        assert not state['errors'] and not state['unexpectedRequests'];await ctx.close()

        ctx,page,state=await fixture(browser,delay=.1)
        await ready(page,'/botox')
        link=page.locator('a[href="/upper-face-botox"]:visible').first
        assert await link.count(), 'expected an existing native upper-face link'
        await link.click()
        await page.wait_for_url(BASE+'/upper-face-botox')
        await page.wait_for_function('document.querySelector("link[rel=canonical]").href.endsWith("/upper-face-botox")')
        title=await page.title();h1=await page.locator('main h1').text_content()
        assert 'بوتاکس' in h1 and await page.locator('main h1').count()==1
        await page.go_back()
        await page.wait_for_url(BASE+'/botox')
        await page.wait_for_function('document.querySelector("link[rel=canonical]").href.endsWith("/botox")')
        assert 'بوتاکس' in await page.locator('main h1').text_content()
        assert guide_count(state)==0 and manifest_count(state)==0
        result['cases'].append({'name':'native internal click and Back keep soft-navigation metadata','destinationTitle':title,'destinationH1':h1,'backUrl':page.url,'guideRequests':guide_count(state),'errors':state['errors']})
        assert not state['unexpectedRequests'],state['unexpectedRequests']
        assert not state['errors'];await ctx.close()

        ctx,page,state=await fixture(browser,fail_guide=True,fail_home_fetch=True)
        await ready(page,'/botox');await page.locator('a[href="/upper-face-botox"]:visible').first.click()
        await page.wait_for_url(BASE+'/upper-face-botox');await page.locator('#guide-search[data-mounted="true"]').wait_for()
        assert 'بوتاکس' in await page.locator('main h1').text_content()
        assert await page.locator('[data-guide-reader]').count()==0
        assert guide_count(state)==0
        result['cases'].append({'name':'focused navigation has no full-reader dependency','url':page.url,'canonical':await page.locator('link[rel="canonical"]').get_attribute('href'),'guideRequests':guide_count(state),'errors':state['errors']})
        assert not state['unexpectedRequests'],state['unexpectedRequests']
        assert not state['errors'];await ctx.close()

        quick_actions={
            'en':('Call the clinic','Chat with Dr. Ghezelbash','Directions to the clinic'),
            'ar-IQ':('اتصل بالعيادة','دردشة مع الدكتور قزلباش','الاتجاهات إلى العيادة'),
            'ckb-IQ':('پەیوەندی بە کلینیک','چات لەگەڵ دکتۆر قزلباش','ڕێگای کلینیک'),
        }
        for path,lang,direction in [('/aesthetic-guide-en','en','ltr'),('/aesthetic-guide-ar-iq','ar-IQ','rtl'),('/aesthetic-guide-ckb-iq','ckb-IQ','rtl')]:
            ctx,page,state=await fixture(browser,javascript=False)
            await page.goto(BASE+path,wait_until='domcontentloaded')
            await check_quick_actions(page,lang,direction,quick_actions[lang])
            assert await page.locator('main a[href="tel:+989308209494"]').is_visible()
            assert await page.locator('main a[href="https://ig.me/m/doctor.ghezelbaash"]').is_visible()
            assert not state['unexpectedRequests'];await ctx.close()
            ctx,page,state=await fixture(browser,delay=.2,fail_guide=True,fail_home_fetch=True,fail_manifest=True);await ready(page,'/botox')
            await page.evaluate('(path)=>{const a=document.createElement("a");a.href=path;document.body.append(a);a.click();a.remove()}',path)
            await page.wait_for_url(BASE+path)
            await page.wait_for_function('(lang)=>document.documentElement.lang===lang',arg=lang)
            actual=await page.locator('html').evaluate('(n)=>({lang:n.lang,dir:n.dir})')
            assert actual=={'lang':lang,'dir':direction},actual
            await check_quick_actions(page,lang,direction,quick_actions[lang])
            assert guide_count(state)==0 and await page.locator('[data-guide-reader]').count()==0
            assert not state['unexpectedRequests'],state['unexpectedRequests']
            assert not state['errors'];result['cases'].append({'name':'focused language entry','path':path,**actual,'guideRequests':guide_count(state),'errors':state['errors']})
            assert (await page.locator('#guide-search').get_attribute('lang'))==lang
            query,loading_prefix,error_prefix={'en':('filler','Preparing','Search'),'ar-IQ':('فيلر','جارٍ','تعذّر'),'ckb-IQ':('فیلەر','گەڕان','بارکردنی')}[lang]
            await page.locator('#guide-search-input').fill(query)
            localized_loading=await page.locator('#guide-search-status').text_content()
            assert localized_loading.startswith(loading_prefix),localized_loading
            await page.wait_for_function('document.querySelector("#guide-search").getAttribute("aria-busy")===null')
            localized_error=await page.locator('#guide-search-status').text_content()
            assert localized_error.startswith(error_prefix),localized_error
            state['failManifest']=False
            await page.locator('#guide-search-input').fill(query+' ')
            await page.wait_for_function('document.querySelectorAll("#guide-search-results a").length>0')
            assert (await page.locator('#guide-search-input').input_value()).strip()==query
            assert await page.locator('html').evaluate('(n)=>({lang:n.lang,dir:n.dir})')==actual
            assert not state['errors'] and not state['unexpectedRequests']
            result['cases'].append({'name':'localized loading/error and query-preserving retry','path':path,'loading':localized_loading,'error':localized_error,'guideRequests':guide_count(state),'errors':state['errors']})
            await ctx.close()

        ctx,page,state=await fixture(browser,javascript=False)
        await page.goto(BASE+'/video-saeed-ghezelbash-kurdish-patient-review',wait_until='domcontentloaded')
        await check_quick_actions(page,'ckb-IQ','rtl',quick_actions['ckb-IQ'])
        assert not state['unexpectedRequests'];await ctx.close()

        ctx,page,state=await fixture(browser)
        await ready(page,'/saeed-ghezelbash-research-education-and-clinical-decisions')
        contrast=await page.locator('#professional-biography-portrait-caption > bdi').evaluate(r'''node=>{
            const luminance = channels => channels.map(channel => channel / 255)
                .map(channel => channel <= .04045 ? channel / 12.92 : ((channel + .055) / 1.055) ** 2.4)
                .reduce((total, channel, index) => total + channel * [.2126, .7152, .0722][index], 0);
            const style = getComputedStyle(node);
            const foreground = luminance(style.color.match(/\d+/g).slice(0, 3).map(Number));
            const backdrop = luminance(style.getPropertyValue('--accent-soft').trim().slice(1)
                .match(/../g).map(channel => parseInt(channel, 16)));
            return (Math.max(foreground, backdrop) + .05) / (Math.min(foreground, backdrop) + .05);
        }''')
        assert contrast>=4.5,contrast
        result['cases'].append({'name':'biography portrait caption contrast','ratio':contrast,'errors':state['errors']})
        assert not state['errors'] and not state['unexpectedRequests'];await ctx.close()
        await browser.close()
    result['passed']=len(result['cases'])
    if OUT:
        OUT.parent.mkdir(parents=True,exist_ok=True)
        OUT.write_text(json.dumps(result,ensure_ascii=False,indent=2))
    print(json.dumps(result,ensure_ascii=False,indent=2))

asyncio.run(main())
