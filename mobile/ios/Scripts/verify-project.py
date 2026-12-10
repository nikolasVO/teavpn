#!/usr/bin/env python3
"""Static audit only. This is NOT a replacement for xcodebuild, iOS rendering or UITest."""
from pathlib import Path
import hashlib, json, plistlib, re, struct, sys, xml.etree.ElementTree as ET
ROOT=Path(__file__).resolve().parents[1]
checks=[]
def check(ok, message):
 checks.append({'check':message,'passed':bool(ok)})
 if not ok: raise AssertionError(message)
def parse_openstep(text):
 text=re.sub(r'^//[^\n]*\n','',text)
 # Xcode saves normal /* object labels */ when editing signing in the UI.
 # Match strings first so comment-looking text inside a script/URL stays intact.
 tokens=[t for t in re.findall(r'"(?:\\.|[^"\\])*"|/\*[\s\S]*?\*/|//[^\n]*|[{}()=;,]|[^\s{}()=;,]+',text)
         if not t.startswith(('/*','//'))]
 i=0
 def take():
  nonlocal i
  t=tokens[i];i+=1;return t
 def value():
  nonlocal i
  t=take()
  if t=='{':
   d={}
   while tokens[i]!='}':
    k=value();assert take()=='=';d[k]=value();assert take()==';'
   take();return d
  if t=='(':
   a=[]
   while tokens[i]!=')':
    a.append(value())
    if tokens[i]==',':take()
   take();return a
  if t.startswith('"'):return json.loads(t)
  return int(t) if t.isdecimal() else t
 result=value();assert i==len(tokens);return result

project=parse_openstep((ROOT/'TeaVPN.xcodeproj/project.pbxproj').read_text())
objects=project['objects']; root=objects[project['rootObject']]
check(root['isa']=='PBXProject','Root Xcode project object exists')
files={}
def walk(gid,base):
 group=objects[gid]
 base=base/group.get('path','')
 for child_id in group['children']:
  check(child_id in objects,'Group child exists: '+child_id)
  child=objects[child_id]
  if child['isa']=='PBXGroup':walk(child_id,base)
  elif child['isa']=='PBXFileReference' and child.get('sourceTree')!='BUILT_PRODUCTS_DIR':
   f=base/child['path'];files[child_id]=f
   check(f.exists(),'Referenced path exists: '+str(f.relative_to(ROOT)))
walk(root['mainGroup'],ROOT)
app=next(o for o in objects.values() if o['isa']=='PBXNativeTarget' and o['name']=='TeaVPN')
compiled=[]
resource_paths=[]
for phase_id in app['buildPhases']:
 phase=objects[phase_id]
 if phase['isa']=='PBXCopyFilesBuildPhase':continue
 for bf in phase.get('files',[]):
  ref=objects[bf]['fileRef'];check(ref in files,'Build file points to local source/resource')
  p=files[ref]
  if phase['isa']=='PBXSourcesBuildPhase':compiled.append(p)
  if phase['isa']=='PBXResourcesBuildPhase':resource_paths.append(p)
check(set(compiled)==set((ROOT/'TeaVPN').rglob('*.swift')) | set((ROOT/'VPNShared').rglob('*.swift')),'All application and shared VPN Swift sources are compiled')
check(not any('IntegrationTemplates' in str(f) for f in compiled),'Incomplete Packet Tunnel template is excluded from app target')
check(ROOT/'TeaVPN/Resources/PrivacyInfo.xcprivacy' in resource_paths,'Privacy manifest is a bundle resource')
check([p for p in resource_paths if p.suffix=='.xcprivacy']==[ROOT/'TeaVPN/Resources/PrivacyInfo.xcprivacy'],'App copies exactly its own privacy manifest')
check(ROOT/'TeaVPN/Resources/Assets.xcassets' in resource_paths,'Asset catalog is a bundle resource')
check(ROOT/'TeaVPN/Configuration/Info.plist' not in resource_paths,'Info.plist is not copied as an ordinary resource')
info=plistlib.loads((ROOT/'TeaVPN/Configuration/Info.plist').read_bytes())
# Shared public config is authoritative in the monorepo.
public=json.loads((ROOT.parent.parent/'config/public.json').read_text())
for source,target in {
 'website_url':'WebsiteURL','api_base_url':'APIBaseURL','checkout_url':'CheckoutURL',
 'support_username':'SupportUsername','privacy_url':'PrivacyURL','terms_url':'TermsURL',
 'google_client_id':'GoogleClientID','telegram_client_id':'TelegramClientID'
}.items():
 check(info['TEAConfiguration'][target]==public[source],'Public config is synchronized: '+source)
check(info['TEAConfiguration']['AllowDevelopmentWebsiteLink']==public['allow_development_website_link'],'Development-only website-link preference synchronized')
privacy=plistlib.loads((ROOT/'TeaVPN/Resources/PrivacyInfo.xcprivacy').read_bytes())
check(privacy['NSPrivacyTracking'] is False,'No tracking declaration for router management and local demo')
check(privacy['NSPrivacyAccessedAPITypes'][0]['NSPrivacyAccessedAPITypeReasons']==['CA92.1'],'UserDefaults required-reason declaration is present')
asset_manifest=json.loads((ROOT/'Design/asset-manifest.json').read_text())
asset_checks=0
for a in asset_manifest:
 svg=ROOT/'Design/OriginalSVG'/(a['asset']+'.svg')
 check(hashlib.sha256(svg.read_bytes()).hexdigest()==a['sha256'],'Original SVG unchanged: '+a['asset'])
 meta=ET.parse(svg).getroot()
 check(float(meta.attrib['width'])==a['width'] and float(meta.attrib['height'])==a['height'],'Original dimensions match manifest: '+a['asset'])
 imageset=ROOT/'TeaVPN/Resources/Assets.xcassets'/(a['asset']+'.imageset')
 contents=json.loads((imageset/'Contents.json').read_text())
 for image in contents['images']:
  data=(imageset/image['filename']).read_bytes()
  check(data[:8]==b'\x89PNG\r\n\x1a\n','Local PNG exists: '+image['filename'])
  w,h=struct.unpack('>II',data[16:24]);scale=int(image['scale'][:-1])
  check(w==int(a['width']*scale) and h==int(a['height']*scale),'Intrinsic asset geometry: '+image['filename'])
  asset_checks+=1
check(asset_checks==81,'All 27 original assets have 1x/2x/3x PNGs')
swift='\n'.join(f.read_text() for f in compiled)
for name in sorted(set(re.findall(r'AssetIcon\(name: "([a-z_]+)"',swift))):
 check((ROOT/'TeaVPN/Resources/Assets.xcassets'/(name+'.imageset')).exists(),'Literal asset callsite resolves: '+name)
for name in ['flag_nl','flag_de','flag_fi','flag_pl','flag_fr','power','check','home','globe','card','user','brand_google','brand_telegram','phone','monitor']:
 check((ROOT/'TeaVPN/Resources/Assets.xcassets'/(name+'.imageset')).exists(),'Dynamic asset callsite resolves: '+name)
check('www.figma.com/api/mcp/asset' not in swift,'No temporary Figma asset URLs in runtime code')
check('import WebKit' not in swift,'Native SwiftUI, not a WebView wrapper')
check('import NetworkExtension' in swift,'Phone VPN uses the system NetworkExtension manager')
tunnel=next(o for o in objects.values() if o['isa']=='PBXNativeTarget' and o['name']=='PacketTunnel')
check(tunnel['productType']=='com.apple.product-type.app-extension','Packet Tunnel is an extension target')
tunnel_compiled=[]
tunnel_resources=[]
for phase_id in tunnel['buildPhases']:
 phase=objects[phase_id]
 if phase['isa']=='PBXSourcesBuildPhase':
  tunnel_compiled.extend(files[objects[bf]['fileRef']] for bf in phase['files'])
 if phase['isa']=='PBXResourcesBuildPhase':
  tunnel_resources.extend(files[objects[bf]['fileRef']] for bf in phase['files'])
check([p for p in tunnel_resources if p.suffix=='.xcprivacy']==[ROOT/'PacketTunnel/PrivacyInfo.xcprivacy'],'Tunnel copies exactly its own privacy manifest')
check(set(tunnel_compiled)==set((ROOT/'PacketTunnel').glob('*.swift')) | set((ROOT/'VPNShared').glob('*.swift')),'Extension compiles provider, engine and shared contracts')
check(any(objects[p]['isa']=='PBXCopyFilesBuildPhase' and objects[p].get('dstSubfolderSpec')==13 for p in app['buildPhases']),'Application embeds its VPN extension')
router_client=(ROOT/'TeaVPN/Core/RouterClient.swift').read_text()
router_account=(ROOT/'TeaVPN/Core/RouterAccountModel.swift').read_text()
check('https://teavpn.cc' in router_client and 'RouterRedirectGuard' in router_client,'Router API has an explicit HTTPS origin and rejects redirects')
check('SecItemAdd' in router_account and 'kSecAttrAccessibleWhenUnlockedThisDeviceOnly' in router_account,'Router tokens and pending command receipts use device-only Keychain storage')
check('credential.pending = RouterPendingCommand' in router_account,'Command intent is stored before router mutation')
check(any(item['NSPrivacyCollectedDataType']=='NSPrivacyCollectedDataTypeEmailAddress' for item in privacy['NSPrivacyCollectedDataTypes']),'Privacy manifest includes account functionality')
check('System VPN connected' in swift and 'VPN is not connected' in swift,'Phone screen distinguishes connected and disconnected system states')
check('vpn.connect(token:' in swift and 'vpn.active' in swift,'Phone connection uses the system VPN model')
check('channel == .development' in swift,'External purchase policy fails closed outside Development')
for scheme in ['TeaVPN Demo','TeaVPN Store Preview','TeaVPN']:
 tree=ET.parse(ROOT/'TeaVPN.xcodeproj/xcshareddata/xcschemes'/(scheme+'.xcscheme'))
 for ref in tree.findall('.//BuildableReference'):
  check(ref.attrib['BlueprintIdentifier'] in objects,'Scheme target resolves: '+scheme)
 check(tree.find('.//TestableReference') is not None,'Scheme includes native UI tests: '+scheme)
check('guard-release.sh' in (ROOT/'TeaVPN.xcodeproj/project.pbxproj').read_text(),'Demo release guard is installed')
for forbidden in ['*.ttf','*.otf','*.p12','*.mobileprovision','*.pem']:
 check(not [p for p in ROOT.rglob(forbidden) if not {'Vendor','build','private','.build'} & set(p.relative_to(ROOT).parts)],'No private keys/certificates or bundled fonts: '+forbidden)
result={'status':'passed','checks':len(checks),'swift_app_sources':len(compiled),'figma_assets':len(asset_manifest),'asset_rasters':asset_checks,'native_build_performed':False,'native_ui_tests_performed':False,'checks_detail':checks}
out=ROOT/'build/verification/static-audit.json';out.parent.mkdir(parents=True,exist_ok=True);out.write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n')
print(json.dumps({k:v for k,v in result.items() if k!='checks_detail'},ensure_ascii=False,indent=2))
