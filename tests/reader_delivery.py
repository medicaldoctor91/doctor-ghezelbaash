"""Exercise lazy Reader delivery, SRI rejection/retry and cross-engine SPA behavior.

Read-only local byte routing. Browser-native CSP and SRI remain enabled. WebKit
is Linux WebKit; Firefox mobile mode tests viewport size, not device emulation.
"""
import argparse
from datetime import datetime, timezone
import hashlib
import json
import mimetypes
import os
from pathlib import Path
import re
from playwright.sync_api import sync_playwright
from browser_smoke import ORIGIN, MIME, local_file, home_metadata


def check_reading_position(page, selector, path, *, follow_link):
    """A correct URL and scroll offset can coexist with an unpainted chunk."""
    page.goto(ORIGIN + '/', wait_until='load')
    page.evaluate("""async ({selector, follow}) => {
        await document.fonts.ready;
        window.__readerReturnDocument = true;
        const el = document.querySelector(selector);
        el.scrollIntoView({block: follow ? 'center' : 'start', behavior: 'instant'});
        if (!follow) window.scrollBy(0, el.getBoundingClientRect().top - 30);
    }""", dict(selector=selector, follow=follow_link))

    def visible_top(top):
        # Test the actual painted element on consecutive frames under the site's CSP.
        return page.evaluate("""async ({selector, top}) => {
            let stable = 0;
            for (let i = 0; i < 240; i++) {
                await new Promise(done => requestAnimationFrame(done));
                const element = document.querySelector(selector);
                const rect = element?.getClientRects()[0];
                if (!rect?.width || !rect.height || document.fonts.status !== 'loaded') {
                    stable = 0;
                    continue;
                }
                const hit = document.elementFromPoint(rect.left + rect.width / 2, rect.top + rect.height / 2);
                const inPlace = top === null || Math.abs(rect.top - top) <= 2;
                stable = location.pathname === '/' && element.contains(hit) && inPlace ? stable + 1 : 0;
                if (stable >= 4) return rect.top;
            }
            throw Error(selector + ' not visible at expected position ' + top);
        }""", dict(selector=selector, top=top))

    top = visible_top(None)
    if follow_link:
        page.locator(selector).click()
    else:
        # A pointer click on an offscreen link would scroll away from this answer.
        page.evaluate("""path => {
            window.saveGuideScrollState();
            document.querySelector('a[href="' + path + '"]').click();
        }""", path)
    page.wait_for_url(ORIGIN + path)
    page.locator(f'link[rel=canonical][href="{ORIGIN + path}"]').wait_for(state='attached')
    if not page.evaluate('path => window.guideReaderState().committedPath === path', path):
        raise ValueError(f'{path} not committed')
    page.go_back()
    page.wait_for_url(ORIGIN + '/')
    page.locator(f'link[rel=canonical][href="{ORIGIN}/"]').wait_for(state='attached')
    after = visible_top(top)
    if not page.evaluate("window.__readerReturnDocument && window.guideReaderState().committedPath === '/'"):
        raise ValueError(f'{selector} not restored in the original document')
    return dict(before=top, after=after)


def main():
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument('dist',type=Path)
    cli.add_argument('--output',type=Path,required=True)
    cli.add_argument('--chromium',help='Optional browser binary; otherwise use Playwright Chromium')
    cli.add_argument('--webkit-library-path')
    cli.add_argument('--engines',default='chromium,firefox,webkit')
    cli.add_argument('--modes',help='Optional comma-separated cases for a targeted rerun')
    args=cli.parse_args();dist=args.dist.resolve()
    if args.webkit_library_path:
        os.environ['LD_LIBRARY_PATH']=args.webkit_library_path+(':'+os.environ['LD_LIBRARY_PATH'] if os.environ.get('LD_LIBRARY_PATH') else '')
    csp=re.search(r'^\s*Content-Security-Policy:\s*(.+)$',(dist/'_headers').read_text(),re.M|re.I)[1]
    home=(dist/'index.html').read_text()
    runtime_tag=re.search(r'<script\b[^>]*\bid="site-runtime"[^>]*>',home)[0]
    runtime=dist/re.search(r'\bsrc="([^"]+)"',runtime_tag)[1].lstrip('/')
    module=json.loads(re.search(r'const GUIDE_SEARCH_ENGINE = (\{[^\n]+\});',runtime.read_text())[1])
    engine_file=dist/module['src'].lstrip('/')
    result={'utc':datetime.now(timezone.utc).isoformat(),'scope':__doc__,'csp':csp,
            'files':{str(p.relative_to(dist)):hashlib.sha256(p.read_bytes()).hexdigest()
                     for p in (dist/'index.html',runtime,engine_file)},'runs':[]}
    def save():args.output.write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n')
    args.output.parent.mkdir(parents=True,exist_ok=True)
    with sync_playwright() as pw:
        for engine in args.engines.split(','):
            browser=getattr(pw,engine).launch(headless=True,**({'executable_path':args.chromium} if engine=='chromium' else {}))
            modes=args.modes.split(',') if args.modes else (['normal'] if engine!='chromium' else ['normal','network-retry','integrity-retry','delay-cancel','timeout-retry'])
            for mode in modes:
                for width in ([390,1366] if mode=='normal' else [390]):
                    errors=[];missing=[];requests=[];held=[];attempts=0
                    def serve(route):
                        nonlocal attempts
                        url=route.request.url
                        if url.startswith('blob:'):route.continue_();return
                        path=local_file(dist,url)
                        if path is None:missing.append(url);route.abort();return
                        requests.append(url)
                        headers={'content-security-policy':csp}
                        if 'guide-search-engine.' in path.name:
                            attempts+=1
                            if attempts==1:
                                if mode=='network-retry':route.fulfill(status=503,body='Unavailable',content_type='text/plain',headers=headers);return
                                if mode=='integrity-retry':route.fulfill(body=path.read_bytes()+b'\nglobalThis.__untrustedEngineRan=true;',content_type='text/javascript',headers=headers);return
                                if mode in ['delay-cancel','timeout-retry']:held.append((route,path));return
                        route.fulfill(path=path,content_type=MIME.get(path.suffix) or mimetypes.guess_type(str(path))[0] or 'application/octet-stream',headers=headers)
                    opts={'viewport':{'width':width,'height':844 if width==390 else 900},'service_workers':'block','reduced_motion':'reduce','locale':'fa-IR','timezone_id':'Asia/Tehran'}
                    if engine!='firefox':opts.update(is_mobile=width==390,has_touch=width==390)
                    context=browser.new_context(**opts);context.route('**/*',serve)
                    page=context.new_page();page.set_default_timeout(20000);page.on('pageerror',lambda exc:errors.append(str(exc)))
                    row={'engine':engine,'browser_version':browser.version,'mode':mode,'viewport':width}
                    try:
                        page.goto(ORIGIN+'/',wait_until='load');before=home_metadata(page)
                        box=page.get_by_role('searchbox').first;box.focus();box.fill('ب')
                        assert attempts==0,'engine fetched before a full query'
                        assert not any('/guide-search.' in u for u in requests),'data fetched before a full query'
                        row['no_search_transfer_before_query']=True
                        page.evaluate('() => { window.__readerDeliveryDocument=1; }')
                        box.fill('پزشک بوتاکس')
                        if mode in ['network-retry','integrity-retry','timeout-retry']:
                            page.wait_for_function("() => !document.getElementById('guide-search').hasAttribute('aria-busy') && document.getElementById('guide-search-status').textContent.includes('تلاش دوباره')",timeout=18000)
                            assert page.locator('#guide-search-results a[href]:visible').count()==0
                            assert page.evaluate('() => globalThis.__untrustedEngineRan !== true')
                            row['failure_disclosed_without_results']=True
                            box.fill('پزشک بوتاکس ')
                        if mode=='delay-cancel':
                            page.wait_for_function("() => document.getElementById('guide-search').getAttribute('aria-busy') === 'true'")
                            assert held,'engine request was not held'
                            box.press('Escape')
                            route,path=held.pop();route.fulfill(path=path,content_type='text/javascript',headers={'content-security-policy':csp})
                            page.wait_for_function("() => !document.getElementById('guide-search').hasAttribute('aria-busy')")
                            assert box.input_value()=='' and page.locator('#guide-search-results').is_hidden()
                            row['late_completion_did_not_reopen_search']=True
                            box.fill('پزشک بوتاکس')
                        first=page.locator('#guide-search-results a[href]:visible').first;first.wait_for(state='visible')
                        row['first_href']=first.get_attribute('href');assert '/botox' in row['first_href']
                        if mode=='timeout-retry':
                            for route,path in held:route.fulfill(path=path,content_type='text/javascript',headers={'content-security-policy':csp})
                            held.clear()
                        expected=2 if mode in ['network-retry','integrity-retry','timeout-retry'] else 1
                        assert attempts==expected,(attempts,expected)
                        row['engine_requests']=attempts
                        first.click()
                        page.wait_for_function("() => location.pathname === '/botox' && document.querySelector('main h1')?.innerText.includes('بوتاکس')")
                        assert page.evaluate('() => window.__readerDeliveryDocument===1'),'full navigation replaced SPA document'
                        assert page.locator('link[rel=canonical]').get_attribute('href')==ORIGIN+'/botox'
                        page.go_back();page.wait_for_function("() => location.pathname==='/' && document.querySelector('link[rel=canonical]')?.href===location.origin+'/'")
                        assert home_metadata(page)==before,'home metadata not restored'
                        row['spa_and_back_metadata']=True
                        if mode == 'normal':
                            practice = '/dr-saeed-ghezelbash-aesthetic-clinic-kermanshah'
                            row['practice_link_return'] = check_reading_position(
                                page, f'#answer-body-filler-hip-dip-buttock-doctor-selection a[href="{practice}"]',
                                practice, follow_link=True)
                            row['answer_return'] = check_reading_position(
                                page, '#answer-filler-vs-surgery-detailed-boundary', '/botox', follow_link=False)
                        assert not errors and not missing,(errors,missing)
                        row['pass']=True
                    except Exception as exc:row.update({'pass':False,'failure':type(exc).__name__+': '+str(exc)})
                    row['page_errors']=errors;row['missing_requests']=missing
                    result['runs'].append(row);context.close();save();print(json.dumps(row,ensure_ascii=False),flush=True)
            browser.close()
    result['pass']=all(r['pass'] for r in result['runs']);result['completed_utc']=datetime.now(timezone.utc).isoformat();save()
    if not result['pass']:raise SystemExit(1)


if __name__=='__main__':main()
