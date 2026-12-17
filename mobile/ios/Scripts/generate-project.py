#!/usr/bin/env python3
"""Dependency-free, deterministic generator of the checked-in Xcode project. No XcodeGen required."""
from pathlib import Path
import hashlib, json, os, re, xml.etree.ElementTree as ET
R=Path(__file__).resolve().parents[1]
existing_project=R/'TeaVPN.xcodeproj/project.pbxproj'
existing_teams=set(re.findall(r'DEVELOPMENT_TEAM"?\s*=\s*"?([A-Z0-9]{10})',existing_project.read_text())) if existing_project.exists() else set()
team=os.environ.get('TEAVPN_APPLE_TEAM_ID',next(iter(existing_teams)) if len(existing_teams)==1 else '')
if team and not re.fullmatch(r'[A-Z0-9]{10}',team):raise ValueError('Invalid Apple development team identifier')
objects={}
def uid(value): return hashlib.sha1(value.encode()).hexdigest()[:24].upper()
def obj(key,isa,**data):
 ident=uid(key);objects[ident]={'isa':isa,**data};return ident
def encode(value,depth=0):
 pad='\t'*depth
 if isinstance(value,dict):
  return '{\n'+''.join('\t'*(depth+1)+json.dumps(k)+' = '+encode(v,depth+1)+';\n' for k,v in value.items())+pad+'}'
 if isinstance(value,list): return '(\n'+''.join('\t'*(depth+1)+encode(v,depth+1)+',\n' for v in value)+pad+')'
 if isinstance(value,int):return str(value)
 return json.dumps(str(value),ensure_ascii=False)
file_refs={}
def reference(path):
 p=Path(path);pstr=str(p)
 if pstr in file_refs:return file_refs[pstr]
 typ={'.swift':'sourcecode.swift','.plist':'text.plist.xml','.entitlements':'text.plist.entitlements','.txt':'text','.xcframework':'wrapper.xcframework','.xcprivacy':'text.xml','.md':'net.daringfireball.markdown','.json':'text.json','.sh':'text.script.sh','.py':'text.script.python','.xcassets':'folder.assetcatalog'}.get(p.suffix,'text')
 f=obj('file:'+pstr,'PBXFileReference',lastKnownFileType=typ,path=p.name,sourceTree='<group>')
 file_refs[pstr]=f;return f
def make_group(path,include=None):
 p=R/path;children=[]
 for c in sorted(p.iterdir(),key=lambda q:(not q.is_dir(),q.name)):
  rel=c.relative_to(R)
  if c.name.startswith('.') or c.name in ['Checks','__pycache__']:continue
  if c.suffix=='.xcassets': children.append(reference(rel))
  elif c.is_dir(): children.append(make_group(rel))
  elif c.suffix in ['.swift','.plist','.entitlements','.txt','.xcprivacy','.md','.json','.sh','.py']:children.append(reference(rel))
 return obj('group:'+str(path),'PBXGroup',children=children,path=str(Path(path).name),sourceTree='<group>')
app_group=make_group(Path('TeaVPN'))
shared_group=make_group(Path('VPNShared'))
tunnel_group=make_group(Path('PacketTunnel'))
core_ref=reference(Path('Vendor/LibXray.xcframework'))
gost_ref=reference(Path('Vendor/TeaGOST.xcframework'))
vendor_group=obj('vendor','PBXGroup',children=[core_ref,gost_ref],path='Vendor',sourceTree='<group>')
tests_group=make_group(Path('Tests'))
scripts_group=make_group(Path('Scripts'))
app_product=obj('product:app','PBXFileReference',explicitFileType='wrapper.application',includeInIndex=0,path='TeaVPN.app',sourceTree='BUILT_PRODUCTS_DIR')
ui_product=obj('product:ui','PBXFileReference',explicitFileType='wrapper.cfbundle',includeInIndex=0,path='TeaVPNUITests.xctest',sourceTree='BUILT_PRODUCTS_DIR')
tunnel_product=obj('product:tunnel','PBXFileReference',explicitFileType='wrapper.app-extension',includeInIndex=0,path='PacketTunnel.appex',sourceTree='BUILT_PRODUCTS_DIR')
products=obj('products','PBXGroup',children=[app_product,ui_product,tunnel_product],name='Products',sourceTree='<group>')
main_group=obj('main','PBXGroup',children=[app_group,shared_group,tunnel_group,vendor_group,tests_group,scripts_group,products],sourceTree='<group>')
app_sources=[];test_sources=[];resources=[];tunnel_sources=[]
for path,ref in file_refs.items():
 if path.endswith('.swift') and path.startswith(('TeaVPN/','VPNShared/')):
  app_sources.append(obj('build:'+path,'PBXBuildFile',fileRef=ref))
 if path.endswith('.swift') and path.startswith(('PacketTunnel/','VPNShared/')):
  tunnel_sources.append(obj('tunnel-build:'+path,'PBXBuildFile',fileRef=ref))
 if path.endswith('.swift') and path.startswith('Tests/TeaVPNUITests/'):
  test_sources.append(obj('build:'+path,'PBXBuildFile',fileRef=ref))
 if path.startswith('TeaVPN/') and (path.endswith('.xcassets') or path.endswith('.xcprivacy') or path.startswith('TeaVPN/Resources/Licenses/')):
  resources.append(obj('build:'+path,'PBXBuildFile',fileRef=ref))
def phase(key,typ,files):return obj(key,typ,buildActionMask=2147483647,files=files,runOnlyForDeploymentPostprocessing=0)
app_src=phase('app:sources','PBXSourcesBuildPhase',app_sources)
app_res=phase('app:resources','PBXResourcesBuildPhase',resources)
app_fw=phase('app:frameworks','PBXFrameworksBuildPhase',[obj('app:gost','PBXBuildFile',fileRef=gost_ref)])
test_src=phase('ui:sources','PBXSourcesBuildPhase',test_sources)
test_res=phase('ui:resources','PBXResourcesBuildPhase',[])
test_fw=phase('ui:frameworks','PBXFrameworksBuildPhase',[])
tunnel_src=phase('tunnel:sources','PBXSourcesBuildPhase',tunnel_sources)
tunnel_res=phase('tunnel:resources','PBXResourcesBuildPhase',[obj('tunnel:privacy','PBXBuildFile',fileRef=file_refs['PacketTunnel/PrivacyInfo.xcprivacy'])])
tunnel_fw=phase('tunnel:frameworks','PBXFrameworksBuildPhase',[obj('tunnel:core','PBXBuildFile',fileRef=core_ref),obj('tunnel:gost','PBXBuildFile',fileRef=gost_ref)])
embed=obj('app:embed','PBXCopyFilesBuildPhase',buildActionMask=2147483647,files=[obj('embed:tunnel','PBXBuildFile',fileRef=tunnel_product,settings={'ATTRIBUTES':['RemoveHeadersOnCopy']})],dstPath='',dstSubfolderSpec=13,name='Embed VPN extension',runOnlyForDeploymentPostprocessing=0)
guard=obj('app:guard','PBXShellScriptBuildPhase',buildActionMask=2147483647,files=[],inputPaths=['$(SRCROOT)/Scripts/guard-release.sh'],outputPaths=[],runOnlyForDeploymentPostprocessing=0,shellPath='/bin/sh',shellScript='"${SRCROOT}/Scripts/guard-release.sh"\n',name='Validate release prerequisites',alwaysOutOfDate=1)

def config_list(owner):
 cs=[]
 for config in ['Debug','StorePreview','Release']:
  project={
    'ALWAYS_SEARCH_USER_PATHS':'NO','CLANG_ENABLE_MODULES':'YES','CLANG_ENABLE_OBJC_ARC':'YES',
    'SDKROOT':'iphoneos','IPHONEOS_DEPLOYMENT_TARGET':'17.0','SWIFT_VERSION':'5.0',
    'SWIFT_STRICT_CONCURRENCY':'targeted','ENABLE_USER_SCRIPT_SANDBOXING':'NO',
    'DEBUG_INFORMATION_FORMAT':'dwarf' if config!='Release' else 'dwarf-with-dsym',
    'SWIFT_OPTIMIZATION_LEVEL':'-Onone' if config!='Release' else '-O',
    'SWIFT_ACTIVE_COMPILATION_CONDITIONS':'DEBUG APP_STORE_PREVIEW' if config=='StorePreview' else ('DEBUG' if config=='Debug' else ''),
    'ONLY_ACTIVE_ARCH':'YES' if config!='Release' else 'NO','ENABLE_TESTABILITY':'YES' if config!='Release' else 'NO'
  }
  if owner=='project': settings=project
  elif owner in ['app','tunnel']: settings={
    'ASSETCATALOG_COMPILER_APPICON_NAME':'AppIcon','CODE_SIGN_STYLE':'Automatic',
    'DEVELOPMENT_TEAM':team,'CURRENT_PROJECT_VERSION':'12','MARKETING_VERSION':'0.5.0',
    'GENERATE_INFOPLIST_FILE':'NO','INFOPLIST_FILE':'TeaVPN/Configuration/Info.plist',
    'PRODUCT_BUNDLE_IDENTIFIER':'app.teavpn.ios','PRODUCT_NAME':'$(TARGET_NAME)',
    'CODE_SIGN_ENTITLEMENTS':'TeaVPN/Configuration/TeaVPN.entitlements',
    'SUPPORTED_PLATFORMS':'iphoneos iphonesimulator','TARGETED_DEVICE_FAMILY':'1,2',
    'SUPPORTS_MACCATALYST':'NO','SUPPORTS_MAC_DESIGNED_FOR_IPHONE_IPAD':'NO',
    'LD_RUNPATH_SEARCH_PATHS':['$(inherited)','@executable_path/Frameworks'],
    'ENABLE_PREVIEWS':'YES','SWIFT_EMIT_LOC_STRINGS':'NO',
    'OTHER_LDFLAGS':['$(inherited)','-lresolv','-framework','Security','-framework','SystemConfiguration'],
  }
  else: settings={
    'CODE_SIGN_STYLE':'Automatic','DEVELOPMENT_TEAM':'','GENERATE_INFOPLIST_FILE':'YES',
    'PRODUCT_BUNDLE_IDENTIFIER':'app.teavpn.ios.uitests','PRODUCT_NAME':'$(TARGET_NAME)',
    'TARGETED_DEVICE_FAMILY':'1,2','TEST_TARGET_NAME':'TeaVPN',
    'LD_RUNPATH_SEARCH_PATHS':['$(inherited)','@executable_path/Frameworks','@loader_path/Frameworks']
  }
  if owner=='tunnel':
   settings.update({'INFOPLIST_FILE':'PacketTunnel/Info.plist','PRODUCT_BUNDLE_IDENTIFIER':'app.teavpn.ios.PacketTunnel','CODE_SIGN_ENTITLEMENTS':'PacketTunnel/PacketTunnel.entitlements','APPLICATION_EXTENSION_API_ONLY':'YES','SKIP_INSTALL':'YES'})
   settings.pop('ASSETCATALOG_COMPILER_APPICON_NAME',None)
  cs.append(obj('config:'+owner+':'+config,'XCBuildConfiguration',name=config,buildSettings=settings))
 return obj('configs:'+owner,'XCConfigurationList',buildConfigurations=cs,defaultConfigurationIsVisible=0,defaultConfigurationName='Debug')
proj_configs=config_list('project');app_configs=config_list('app');ui_configs=config_list('ui');tunnel_configs=config_list('tunnel')
project_id=uid('project');app_id=uid('target:app');ui_id=uid('target:ui');tunnel_id=uid('target:tunnel')
proxy=obj('ui:proxy','PBXContainerItemProxy',containerPortal=project_id,proxyType=1,remoteGlobalIDString=app_id,remoteInfo='TeaVPN')
dep=obj('ui:dependency','PBXTargetDependency',target=app_id,targetProxy=proxy)
tunnel_proxy=obj('tunnel:proxy','PBXContainerItemProxy',containerPortal=project_id,proxyType=1,remoteGlobalIDString=tunnel_id,remoteInfo='PacketTunnel')
tunnel_dep=obj('tunnel:dependency','PBXTargetDependency',target=tunnel_id,targetProxy=tunnel_proxy)
obj('target:app','PBXNativeTarget',buildConfigurationList=app_configs,buildPhases=[guard,app_src,app_fw,app_res,embed],buildRules=[],dependencies=[tunnel_dep],name='TeaVPN',productName='TeaVPN',productReference=app_product,productType='com.apple.product-type.application')
obj('target:tunnel','PBXNativeTarget',buildConfigurationList=tunnel_configs,buildPhases=[tunnel_src,tunnel_fw,tunnel_res],buildRules=[],dependencies=[],name='PacketTunnel',productName='PacketTunnel',productReference=tunnel_product,productType='com.apple.product-type.app-extension')
obj('target:ui','PBXNativeTarget',buildConfigurationList=ui_configs,buildPhases=[test_src,test_fw,test_res],buildRules=[],dependencies=[dep],name='TeaVPNUITests',productName='TeaVPNUITests',productReference=ui_product,productType='com.apple.product-type.bundle.ui-testing')
obj('project','PBXProject',attributes={'BuildIndependentTargetsInParallel':'YES','LastUpgradeCheck':'2600','TargetAttributes':{app_id:{'CreatedOnToolsVersion':'26.0'},tunnel_id:{'CreatedOnToolsVersion':'26.0'},ui_id:{'CreatedOnToolsVersion':'26.0','TestTargetID':app_id}}},buildConfigurationList=proj_configs,compatibilityVersion='Xcode 14.0',developmentRegion='ru',hasScannedForEncodings=0,knownRegions=['ru','en','Base'],mainGroup=main_group,productRefGroup=products,projectDirPath='',projectRoot='',targets=[app_id,ui_id,tunnel_id])
root={'archiveVersion':1,'classes':{},'objectVersion':56,'objects':objects,'rootObject':project_id}
project=R/'TeaVPN.xcodeproj';project.mkdir(exist_ok=True)
(project/'project.pbxproj').write_text('// !$*UTF8*$!\n'+encode(root)+'\n')
(project/'project.xcworkspace').mkdir(exist_ok=True)
(project/'project.xcworkspace/contents.xcworkspacedata').write_text('<?xml version="1.0" encoding="UTF-8"?>\n<Workspace version="1.0"><FileRef location="self:"/></Workspace>\n')

scheme_dir=project/'xcshareddata/xcschemes';scheme_dir.mkdir(parents=True,exist_ok=True)
for name,config in [('TeaVPN Demo','Debug'),('TeaVPN Store Preview','StorePreview'),('TeaVPN','Release')]:
 scheme=ET.Element('Scheme',LastUpgradeVersion='1600',version='1.7')
 build=ET.SubElement(scheme,'BuildAction',parallelizeBuildables='YES',buildImplicitDependencies='YES')
 entries=ET.SubElement(build,'BuildActionEntries')
 def buildable(parent,which):
  is_app=which=='app'
  return ET.SubElement(parent,'BuildableReference',BuildableIdentifier='primary',BlueprintIdentifier=app_id if is_app else ui_id,BuildableName='TeaVPN.app' if is_app else 'TeaVPNUITests.xctest',BlueprintName='TeaVPN' if is_app else 'TeaVPNUITests',ReferencedContainer='container:TeaVPN.xcodeproj')
 for which in ['app','ui']:
  entry=ET.SubElement(entries,'BuildActionEntry',buildForTesting='YES',buildForRunning='YES' if which=='app' else 'NO',buildForProfiling='YES' if which=='app' else 'NO',buildForArchiving='YES' if which=='app' else 'NO',buildForAnalyzing='YES' if which=='app' else 'NO')
  buildable(entry,which)
 test=ET.SubElement(scheme,'TestAction',buildConfiguration=config,selectedDebuggerIdentifier='Xcode.DebuggerFoundation.Debugger.LLDB',selectedLauncherIdentifier='Xcode.IDEFoundation.Launcher.LLDB',shouldUseLaunchSchemeArgsEnv='YES')
 testables=ET.SubElement(test,'Testables');testable=ET.SubElement(testables,'TestableReference',skipped='NO');buildable(testable,'ui')
 launch=ET.SubElement(scheme,'LaunchAction',buildConfiguration=config,selectedDebuggerIdentifier='Xcode.DebuggerFoundation.Debugger.LLDB',selectedLauncherIdentifier='Xcode.IDEFoundation.Launcher.LLDB',launchStyle='0',useCustomWorkingDirectory='NO',ignoresPersistentStateOnLaunch='NO',debugDocumentVersioning='YES',debugServiceExtension='internal',allowLocationSimulation='YES')
 runnable=ET.SubElement(launch,'BuildableProductRunnable',runnableDebuggingMode='0');buildable(runnable,'app')
 profile=ET.SubElement(scheme,'ProfileAction',buildConfiguration='Release',shouldUseLaunchSchemeArgsEnv='YES',savedToolIdentifier='',useCustomWorkingDirectory='NO',debugDocumentVersioning='YES')
 runnable=ET.SubElement(profile,'BuildableProductRunnable',runnableDebuggingMode='0');buildable(runnable,'app')
 ET.SubElement(scheme,'AnalyzeAction',buildConfiguration=config)
 ET.SubElement(scheme,'ArchiveAction',buildConfiguration='Release',revealArchiveInOrganizer='YES')
 ET.indent(scheme)
 ET.ElementTree(scheme).write(scheme_dir/(name+'.xcscheme'),encoding='utf-8',xml_declaration=True)
print(json.dumps({'appTarget':app_id,'uiTestTarget':ui_id,'sourceFiles':len(app_sources),'uiTestFiles':len(test_sources),'resources':len(resources),'objects':len(objects)},indent=2))
