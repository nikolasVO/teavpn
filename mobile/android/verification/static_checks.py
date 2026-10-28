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
check('27 local SVG assets',len(svgs)==27)
for p in svgs:
    n=ET.parse(p).getroot()
    check('SVG parse and dimensions: '+p.name,len(p.read_bytes())>40 and bool(n.get('width')) and bool(n.get('height')))
manifest=ET.parse(ROOT/'app/src/main/AndroidManifest.xml').getroot()
android='{http://schemas.android.com/apk/res/android}'
permissions=[n.get(android+'name') for n in manifest.findall('uses-permission')]
check('demo requests no INTERNET permission','android.permission.INTERNET' not in permissions)
check('demo registers no fake VpnService',not manifest.findall('.//service'))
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
check('19 routes',len(routes)==19)
check('literal navigation routes resolve',refs.issubset(routes))
build=(ROOT/'app/build.gradle.kts').read_text()
for flavor in ['website','googlePlay','rustore']:check('build flavor: '+flavor,f'create("{flavor}")' in build)
check('Play external purchase flag false',bool(re.search(r'create\("googlePlay"\).*?ALLOW_EXTERNAL_PURCHASE", "false"',build,re.S)))
check('release demo guard','allowDemoRelease' in build)
check('demo is explicit','"DEMO_MODE", "true"' in build)
check('no credential file delivered',not (ROOT/'keystore.properties').exists() and not list(ROOT.rglob('*.jks')))
check('no font files delivered',not [p for p in ROOT.rglob('*') if p.suffix.lower() in ['.ttf','.otf','.woff','.woff2']])
check('Google and Telegram placeholders present','integration="Telegram"' in kt and 'integration="Google"' in kt)
check('passwords not saveable','rememberSaveable' not in (ROOT/'app/src/main/java/app/teavpn/android/ui/screens/AuthScreens.kt').read_text())
prefs=(ROOT/'app/src/main/java/app/teavpn/android/data/PreferencesStore.kt').read_text()
check('UI preference storage has no password/token keys',not re.search(r'putString\("(?:password|token|secret)',prefs,re.I))
result={'scope':'Static project checks; Android compilation NOT performed','passed':len(checks),'checks':checks}
print(json.dumps(result,indent=2,ensure_ascii=False))
