"""Unprivileged Chromium job. Its Linux netns has no route except loopback."""
import asyncio
import fcntl
import hashlib
import json
from pathlib import Path
import re
import socket
import struct
import sys
import time

from .guard import MAX_REQUESTS, SCENARIO_SECONDS, Rejected, approved_url, hostname, public_ip
from .profiles import scenario_digest

LOCALE = 'ru-RU'
BODY_LIMIT = 200_000


def dependency_observation(host, service_id):
    """A blocked dependency is unverified metadata, never evidence of RU-only access."""
    import ipaddress
    try:
        domain=hostname(host)
        try:ipaddress.ip_address(domain);return None
        except ValueError:pass
        if domain.endswith(('.local','.internal','.localhost','.invalid','.test','.onion')):
            return None
        row={'domain':domain,'kind':'blocked_subresource'}
        row['evidence_sha256']=hashlib.sha256(json.dumps({**row,'service_id':service_id},sort_keys=True).encode()).hexdigest()
        return row
    except Rejected:
        return None


def classification(*, status_code, heading, blocking_text, scenario_completed,
                   profile_verified, essential_failures=0, security_failures=0):
    """Reproducible rules; a footer mentioning VPN is never a denial signal."""
    visible = ' '.join(blocking_text.lower().split())
    title = ' '.join(heading.lower().split())
    blocking = bool(re.search(r'доступ (?:временно )?(?:ограничен|запрещ[её]н)|access denied|request blocked|страница недоступна', title))
    explicit = blocking and bool(re.search(r'отключ\S*\s+(?:ваш\S*\s+)?vpn|vpn[^.\n]{0,100}(?:огранич|запрещ|недоступ)|(?:vpn|proxy) (?:is |are )?(?:not allowed|blocked|restricted)', visible))
    common = {'explicit_restriction':False, 'visible_blocking_message':False, 'verified_api_denial':False}
    if security_failures:
        return {'status':'PARTIAL_FAILURE','reason':'resource_security_boundary','confidence':'low',**common}
    if status_code == 429:
        return {'status':'RATE_LIMITED','reason':'http_429','confidence':'high',**common}
    if status_code == 401 or re.search(r'^(?:необходима авторизация|требуется вход|sign in required|authentication required)$', title):
        return {'status':'AUTH_REQUIRED','reason':'public_scenario_requires_auth','confidence':'high',**common}
    if re.search(r'подтвердите.{0,40}(?:человек|робот)|проверка (?:браузера|безопасности)|captcha|verify.{0,30}human|just a moment', title):
        return {'status':'CAPTCHA_OR_BOT_CHALLENGE','reason':'visible_bot_challenge','confidence':'high',**common}
    if explicit and not scenario_completed:
        return {'status':'EXPLICIT_VPN_RESTRICTION','reason':'visible_explicit_vpn_block','confidence':'high',
                'explicit_restriction':True,'visible_blocking_message':True,'verified_api_denial':False}
    if status_code in (403, 451) or blocking:
        return {'status':'ACCESS_DENIED_UNCLASSIFIED','reason':'denial_cause_unproven','confidence':'medium',
                'explicit_restriction':False,'visible_blocking_message':blocking,'verified_api_denial':False}
    if essential_failures:
        return {'status':'PARTIAL_FAILURE','reason':'essential_api_or_document_failed','confidence':'high',**common}
    if scenario_completed and profile_verified:
        return {'status':'AVAILABLE','reason':'public_catalog_scenario_completed','confidence':'high',**common}
    return {'status':'INCONCLUSIVE','reason':'catalog_observed_profile_pending_review' if scenario_completed else 'scenario_not_completed',
            'confidence':'low',**common}


def assert_isolation(expected_namespace):
    if sys.platform != 'linux' or str(Path('/proc/self/ns/net').stat().st_ino) != str(expected_namespace):
        raise Rejected('renderer_requires_owned_network_namespace')
    # Loaded tunnel modules can create inert fallback devices in every new
    # namespace. They have no addresses/routes and an unprivileged renderer
    # cannot bring them up. Inspect actual namespace flags, never sysfs mounts.
    fallback = {'tunl0','gre0','gretap0','erspan0','ip_vti0','ip6_vti0','sit0','ip6tnl0','ip6gre0'}
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as control:
        for _, name in socket.if_nameindex():
            flags = struct.unpack_from('H', fcntl.ioctl(control, 0x8913, struct.pack('256s', name.encode())), 16)[0]
            if name != 'lo' and (name not in fallback or flags & 1):
                raise Rejected('renderer_has_external_interface')
    if len(Path('/proc/net/route').read_text().splitlines()) != 1:
        raise Rejected('renderer_has_external_route')
    import os
    if os.geteuid() == 0:
        raise Rejected('renderer_must_be_unprivileged')


async def run_browser(job):
    from playwright.async_api import async_playwright
    profile = job['profile']
    roots = profile['allowed_domains'] + [job['observation_host']]
    approved_url(profile['url'], profile['allowed_domains'])
    approved_url(job['observation_url'], [job['observation_host']])
    expected_ip = public_ip(job['expected_exit_ip'])
    result = {'schema_version':1,'service_id':profile['service_id'],'scenario_id':profile['scenario_id'],
              'profile_revision':profile['revision'],'egress_id':job['egress_id'],
              'expected_exit_ip':expected_ip,'exit_ip':None,'egress_verified':False,'checked_at':time.time(),
              'scenario_completed':False,'profile_verified':profile['profile_status']=='VERIFIED',
              'environment_sha256':hashlib.sha256(b'isolated-renderer-not-started').hexdigest(),
              'explicit_restriction':False,'visible_blocking_message':False,'verified_api_denial':False,
              'status':'NETWORK_ERROR','reason':'browser_or_egress_preflight_failed','confidence':'low'}
    evidence = {'scenario_definition_sha256':scenario_digest(profile),
                'request_count':0,'blocked_resource_hosts':[],'dependency_observations':[],
                'blocked_reference_evidence':[],'failed_essential_resources':0,
                'response_status_counts':{},'catalog_product_links':0,'visible_price_count':0}
    security = set()
    failed_api = set()
    seen_api = set()
    request_count = 0
    browser = context = None
    stage='browser_launch_failed'
    try:
        async with async_playwright() as playwright:
            browser = await playwright.chromium.launch(headless=True, chromium_sandbox=True,
                proxy={'server':'http://127.0.0.1:'+str(job['proxy_port']),
                       'username':job['proxy_username'],'password':job['proxy_password'],'bypass':''},
                args=['--disable-quic','--force-webrtc-ip-handling-policy=disable_non_proxied_udp',
                      '--disable-background-networking','--disable-component-update',
                      '--disable-features=MediaRouter','--renderer-process-limit=4'],timeout=10_000)
            result['environment_sha256'] = hashlib.sha256(json.dumps({'browser':'chromium','version':browser.version,
                'playwright':'1.64.1','locale':LOCALE,'timezone':'UTC','session':'fresh-no-user-cookies',
                'scenario_engine':1},sort_keys=True).encode()).hexdigest()
            stage='browser_context_failed'
            context = await browser.new_context(locale=LOCALE, timezone_id='UTC', service_workers='block',
                accept_downloads=False, ignore_https_errors=False, viewport={'width':1280,'height':900})
            async def route_request(route):
                nonlocal request_count
                request = route.request;request_count += 1
                try:
                    approved_url(request.url, roots)
                    if request.method not in ('GET','HEAD') or request_count > MAX_REQUESTS:
                        raise Rejected('method_or_request_limit')
                    depth = 0;previous = request.redirected_from
                    while previous:
                        depth += 1;previous = previous.redirected_from
                    if depth > 4:
                        raise Rejected('redirect_limit')
                    if request.resource_type in ('media','font'):
                        await route.abort('blockedbyclient');return
                    await route.continue_()
                except Exception as error:
                    security.add(str(error) if isinstance(error, Rejected) else 'invalid_resource')
                    # Domain hashes are finite diagnostic evidence, never metric labels.
                    from urllib.parse import urlsplit
                    host = urlsplit(request.url).hostname or 'invalid'
                    if request.resource_type != 'document' and str(error)=='unapproved_resource_domain':
                        observation=dependency_observation(host,profile['service_id'])
                        if observation and len(evidence['dependency_observations'])<24 and observation not in evidence['dependency_observations']:
                            evidence['dependency_observations'].append(observation)
                            try:
                                source_host=approved_url(request.frame.url,profile['allowed_domains'])
                                reference={'domain':observation['domain'],'initiator_origin':'https://'+source_host,
                                    'resource_type':request.resource_type,'kind':'browser_subresource_reference',
                                    'path_sha256':hashlib.sha256(urlsplit(request.url).path.encode()).hexdigest()}
                                reference['reference_sha256']=hashlib.sha256(json.dumps(reference,sort_keys=True).encode()).hexdigest()
                                evidence['blocked_reference_evidence'].append(reference)
                            except Exception:pass
                    if len(evidence['blocked_resource_hosts']) < 24:
                        digest = hashlib.sha256(host.encode()).hexdigest()
                        if digest not in evidence['blocked_resource_hosts']:evidence['blocked_resource_hosts'].append(digest)
                    await route.abort('blockedbyclient')
            await context.route('**/*', route_request)
            await context.route_web_socket('**/*', lambda route: route.close())
            context.on('page', lambda page: page.on('dialog', lambda dialog: dialog.dismiss()))
            page = await context.new_page();page.set_default_timeout(3_000)
            async def response_observed(response):
                code = str(response.status)
                evidence['response_status_counts'][code] = evidence['response_status_counts'].get(code,0)+1
                for api in profile.get('essential_api',[]):
                    from urllib.parse import urlsplit
                    parsed = urlsplit(response.url)
                    if parsed.hostname == api['host'] and re.fullmatch(api['path_pattern'], parsed.path):
                        seen_api.add(api['id'])
                        if response.status not in api['success_statuses']:failed_api.add(api['id'])
            page.on('response', response_observed)
            # This navigation uses exactly the proxy and browser context of the scenario.
            stage='controlled_egress_preflight_failed'
            observed = await page.goto(job['observation_url'], wait_until='domcontentloaded', timeout=8_000)
            if observed is None or observed.status != 200 or observed.url!=job['observation_url'] or page.url!=job['observation_url']:
                raise Rejected('egress_observation_failed')
            raw = await page.locator('body').inner_text(timeout=2_000)
            if len(raw)>1024:
                raise Rejected('egress_observation_response_limit')
            receipt = json.loads(raw)
            if public_ip(receipt['exit_ip']) != expected_ip or receipt.get('source')!='teavpn-controlled-endpoint':
                raise Rejected('observed_egress_ip_mismatch')
            result.update(exit_ip=expected_ip,egress_verified=True)
            page = await context.new_page();page.set_default_timeout(3_000)
            page.on('response', response_observed)
            stage='public_scenario_navigation_failed'
            response = await page.goto(profile['url'], wait_until='domcontentloaded', timeout=15_000)
            status = response.status if response else None
            deadline = time.monotonic()+12
            features = {}
            while time.monotonic()<deadline:
                stage='public_scenario_dom_failed'
                features = await page.evaluate('''({pattern,heading}) => {
                    const visible = el => {
                        const b=el.getBoundingClientRect();
                        if(!b.width||!b.height||getComputedStyle(el).visibility==='hidden')return false;
                        const x=Math.min(innerWidth-1,Math.max(0,b.x+b.width/2));
                        const y=Math.min(innerHeight-1,Math.max(0,b.y+b.height/2));
                        if(b.bottom<0||b.top>innerHeight)return false;
                        const top=document.elementFromPoint(x,y);return !!top&&(el.contains(top)||top.contains(el));
                    };
                    const titles = [...document.querySelectorAll('h1,[role="heading"],[role="alert"],[aria-modal="true"]')]
                        .filter(visible).slice(0,40).map(e=>e.innerText.slice(0,300));
                    const text = (document.body?.innerText||'').slice(0,200000);
                    const product = pattern ? new RegExp(pattern) : null;
                    const links = [...document.querySelectorAll('a[href]')].slice(0,5000)
                        .filter(e=>visible(e)&&product&&product.test(e.href)).map(e=>e.href);
                    return {heading:titles.join(' | '),blocking_text:text.slice(0,6000),
                        expected_heading:titles.some(t=>t.trim()===heading),products:new Set(links).size,
                        prices:(text.match(/(?:\\d[\\d\\s]*\\s*(?:₽|руб\\.))/g)||[]).length};
                }''', {'pattern':profile.get('product_link_pattern'),'heading':profile.get('expected_heading')})
                completed = bool(profile['scenario_id']=='public-catalog-v1' and features['expected_heading']
                    and features['products']>=profile.get('min_product_links',3) and features['prices']>=3)
                missing_api={row['id'] for row in profile.get('essential_api',[])}-seen_api
                provisional = classification(status_code=status,heading=features['heading'],blocking_text=features['blocking_text'],
                    scenario_completed=completed,profile_verified=result['profile_verified'],essential_failures=len(failed_api),security_failures=len(security))
                if (completed and not missing_api) or provisional['status'] not in ('INCONCLUSIVE','PARTIAL_FAILURE','AVAILABLE'):
                    break
                await page.wait_for_timeout(300)
            if missing_api:
                failed_api.update(missing_api)
                provisional=classification(status_code=status,heading=features['heading'],blocking_text=features['blocking_text'],
                    scenario_completed=completed,profile_verified=result['profile_verified'],essential_failures=len(failed_api),security_failures=len(security))
            evidence.update(request_count=request_count,failed_essential_resources=len(failed_api),
                            security_failure_codes=sorted(security),
                            catalog_product_links=features.get('products',0),visible_price_count=features.get('prices',0))
            result.update(provisional,scenario_completed=completed)
    except Exception as error:
        result.update(status='NETWORK_ERROR',reason=str(error) if isinstance(error,Rejected) else stage,confidence='low')
    finally:
        if context is not None:
            try:await context.close()
            except Exception:pass
        if browser is not None:
            try:await browser.close()
            except Exception:pass
    # Never retain HTML, visible text, complete URLs, headers, cookies or screenshots.
    result['evidence'] = evidence
    result['dependency_observations'] = evidence['dependency_observations']
    result['evidence_sha256'] = hashlib.sha256(json.dumps(evidence,sort_keys=True,separators=(',',':')).encode()).hexdigest()
    result['checked_at'] = time.time()
    return result


async def main_async():
    job = json.load(sys.stdin)
    assert_isolation(job['namespace_inode'])
    result = await asyncio.wait_for(run_browser(job), SCENARIO_SECONDS+10)
    print(json.dumps(result),flush=True)


def main():
    asyncio.run(main_async())


if __name__=='__main__':main()
