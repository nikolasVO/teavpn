#!/usr/bin/env python3
"""Offline checks; not a replacement for Android compilation or instrumentation."""
from pathlib import Path
import json,re,xml.etree.ElementTree as ET
ROOT=Path(__file__).resolve().parents[1]
checks=[]
def check(name,condition):
    if not condition: raise AssertionError(name)
    checks.append(name)
assets=ROOT/'app/src/main/assets/figma'
svgs=list(assets.glob('*.svg'))
check('27 imported SVG assets and two local router icons',len(svgs)==29 and {'code.svg','wifi.svg'}.issubset({p.name for p in svgs}))
for p in svgs:
    n=ET.parse(p).getroot()
    check('SVG parse and dimensions: '+p.name,len(p.read_bytes())>40 and bool(n.get('width')) and bool(n.get('height')))
manifest=ET.parse(ROOT/'app/src/main/AndroidManifest.xml').getroot()
android='{http://schemas.android.com/apk/res/android}'
permissions=[n.get(android+'name') for n in manifest.findall('uses-permission')]
check('router account API has INTERNET permission','android.permission.INTERNET' in permissions)
services=manifest.findall('.//service')
check('real VPN service is protected by Android BIND_VPN_SERVICE',len(services)==1 and services[0].get(android+'permission')=='android.permission.BIND_VPN_SERVICE' and services[0].get(android+'exported')=='false')
app=manifest.find('application')
check('backup disabled',app.get(android+'allowBackup')=='false')
check('cleartext disabled',app.get(android+'usesCleartextTraffic')=='false')
for p in (ROOT/'app/src/main/res').rglob('*.xml'):ET.parse(p)
check('all resource XML parses',True)
kt='\n'.join(p.read_text() for p in (ROOT/'app/src/main/java').rglob('*.kt'))
check('no temporary Figma URLs in runtime source','www.figma.com/api/mcp/asset' not in kt)
refs=set(re.findall(r'Tea(?:Icon|Asset)\("([\w_]+)"',kt))
for name in refs:check('static asset referenced exists: '+name,(assets/(name+'.svg')).is_file())
models=(ROOT/'core/src/main/kotlin/app/teavpn/core/Models.kt').read_text()
for code in ['nl','de','fi','pl','fr']:
    check('flag mapping: '+code,('"flag_'+code+'"') in models and (assets/('flag_'+code+'.svg')).is_file())
nav=(ROOT/'app/src/main/java/app/teavpn/android/ui/navigation/TeaApp.kt').read_text()
routes=set(re.findall(r'composable\("([\w-]+)"',nav))
refs=set(re.findall(r'navigate\("([\w-]+)"',kt))
check('23 routes including router settings and provider sign-in',len(routes)==23 and {'router','router-exceptions','router-regions','telegram-login'}.issubset(routes))
check('literal navigation routes resolve',refs.issubset(routes))
build=(ROOT/'app/build.gradle.kts').read_text()
for flavor in ['website','googlePlay','rustore']:check('build flavor: '+flavor,f'create("{flavor}")' in build)
check('Play external purchase flag false',bool(re.search(r'create\("googlePlay"\).*?ALLOW_EXTERNAL_PURCHASE", "false"',build,re.S)))
check('official release candidate requires pinned owner certificate',all(value in build for value in ['officialReleaseCandidate','configuredSigningCertificate() == officialSigningSha256','TEAVPN_ANDROID_SIGNING_PROPERTIES']))
check('legacy QA release override remains explicit','allowDemoRelease' in build)
check('demo is optional rather than the normal app flow','"DEMO_MODE", "false"' in build and 'if(demoMode)HomeScreen' in nav)
check('no credential file delivered',not (ROOT/'keystore.properties').exists() and not list(ROOT.rglob('*.jks')))
check('no font files delivered',not [p for p in ROOT.rglob('*') if p.suffix.lower() in ['.ttf','.otf','.woff','.woff2']])
check('native email, Telegram and Google have real API flows','LiveLoginScreen(live,navigate)' in nav and all(endpoint in kt for endpoint in ['/auth/telegram/start','/auth/email','/auth/google/start','/auth/providers']))
check('passwords not saveable','rememberSaveable' not in (ROOT/'app/src/main/java/app/teavpn/android/ui/screens/AuthScreens.kt').read_text())
prefs=(ROOT/'app/src/main/java/app/teavpn/android/data/PreferencesStore.kt').read_text()
check('UI preference storage has no password/token keys',not re.search(r'putString\("(?:password|token|secret)',prefs,re.I))
router_root=ROOT/'app/src/main/java/app/teavpn/android'
router_api=(router_root/'data/RouterApi.kt').read_text()
router_store=(router_root/'data/RouterSessionStore.kt').read_text()
check('router HTTPS origin fixed','URL("https://teavpn.cc$path")' in router_api)
check('credential redirects disabled','instanceFollowRedirects = false' in router_api)
check('router session uses Keystore and AES-GCM','AndroidKeyStore' in router_store and 'AES/GCM/NoPadding' in router_store)
check('router credentials not in saveable UI','rememberSaveable' not in (router_root/'ui/screens/RouterScreen.kt').read_text())
check('native passwords not in saveable UI','rememberSaveable' not in (router_root/'ui/screens/LiveAccountScreens.kt').read_text())
check('phone core build verifies locked SHA256',all(value in build for value in ['phoneCoreLock["aar_sha256"]','sha == phoneCoreSha256','verifyPhoneCore']))
result={'scope':'Static project checks; build/runtime evidence is recorded separately','passed':len(checks),'checks':checks}
print(json.dumps(result,indent=2,ensure_ascii=False))
