#!/usr/bin/env python3
"""Generate the checked-in tvOS project deterministically, without XcodeGen or packages."""
from pathlib import Path
import hashlib
import json
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
objects = {}


def uid(value):
    return hashlib.sha1(value.encode()).hexdigest()[:24].upper()


def obj(key, isa, **data):
    identifier = uid(key)
    objects[identifier] = {"isa": isa, **data}
    return identifier


def encode(value, depth=0):
    pad = "\t" * depth
    if isinstance(value, dict):
        return "{\n" + "".join("\t" * (depth + 1) + json.dumps(key) + " = " + encode(item, depth + 1) + ";\n" for key, item in value.items()) + pad + "}"
    if isinstance(value, list):
        return "(\n" + "".join("\t" * (depth + 1) + encode(item, depth + 1) + ",\n" for item in value) + pad + ")"
    if isinstance(value, int):
        return str(value)
    return json.dumps(str(value), ensure_ascii=False)


source_files = [str(path.relative_to(ROOT)) for path in sorted((ROOT / "Sources").glob("*.swift"))]
shared_files = ["../../mobile/ios/TeaVPN/Core/" + name for name in ("Models.swift", "ConnectionMachine.swift", "SettingsRepository.swift")]
resources = ["Resources/PrivacyInfo.xcprivacy", "Resources/TVAssets.xcassets"]
for path in source_files + shared_files + resources:
    if not (ROOT / path).exists():
        raise SystemExit("Missing source/resource: " + path)


def reference(path):
    suffix = Path(path).suffix
    kind = {".swift": "sourcecode.swift", ".plist": "text.plist.xml", ".xcprivacy": "text.xml", ".xcassets": "folder.assetcatalog"}.get(suffix, "text")
    return obj("file:" + path, "PBXFileReference", lastKnownFileType=kind, name=Path(path).name, path=path, sourceTree="SOURCE_ROOT")


references = {path: reference(path) for path in source_files + shared_files + resources + ["Configuration/Info.plist"]}
sources_group = obj("group:sources", "PBXGroup", name="Apple TV Sources", children=[references[path] for path in source_files], sourceTree="<group>")
shared_group = obj("group:shared", "PBXGroup", name="Shared iOS Core (source references)", children=[references[path] for path in shared_files], sourceTree="<group>")
resources_group = obj("group:resources", "PBXGroup", name="Configuration & Privacy", children=[references[path] for path in resources + ["Configuration/Info.plist"]], sourceTree="<group>")
product = obj("product", "PBXFileReference", explicitFileType="wrapper.application", includeInIndex=0, path="TeaTV.app", sourceTree="BUILT_PRODUCTS_DIR")
products = obj("group:products", "PBXGroup", name="Products", children=[product], sourceTree="<group>")
main_group = obj("group:main", "PBXGroup", children=[sources_group, shared_group, resources_group, products], sourceTree="<group>")


def phase(name, kind, paths):
    return obj(name, kind, buildActionMask=2147483647,
               files=[obj("build:" + path, "PBXBuildFile", fileRef=references[path]) for path in paths], runOnlyForDeploymentPostprocessing=0)


source_phase = phase("phase:sources", "PBXSourcesBuildPhase", source_files + shared_files)
resource_phase = phase("phase:resources", "PBXResourcesBuildPhase", resources)
framework_phase = phase("phase:frameworks", "PBXFrameworksBuildPhase", [])


def configs(owner):
    configurations = []
    for name in ("Debug", "Release"):
        if owner == "project":
            settings = {
                "ALWAYS_SEARCH_USER_PATHS": "NO", "CLANG_ENABLE_MODULES": "YES", "CLANG_ENABLE_OBJC_ARC": "YES",
                "SDKROOT": "appletvos", "TVOS_DEPLOYMENT_TARGET": "17.0", "SWIFT_VERSION": "5.0",
                "SWIFT_STRICT_CONCURRENCY": "targeted", "DEBUG_INFORMATION_FORMAT": "dwarf" if name == "Debug" else "dwarf-with-dsym",
                "SWIFT_OPTIMIZATION_LEVEL": "-Onone" if name == "Debug" else "-O",
                "SWIFT_ACTIVE_COMPILATION_CONDITIONS": "DEBUG" if name == "Debug" else "",
                "ONLY_ACTIVE_ARCH": "YES" if name == "Debug" else "NO",
            }
        else:
            settings = {
                "CODE_SIGN_STYLE": "Automatic", "DEVELOPMENT_TEAM": "", "CURRENT_PROJECT_VERSION": "1", "MARKETING_VERSION": "0.1.0",
                "GENERATE_INFOPLIST_FILE": "NO", "INFOPLIST_FILE": "Configuration/Info.plist",
                "PRODUCT_BUNDLE_IDENTIFIER": "app.teavpn.tv.demo", "PRODUCT_NAME": "$(TARGET_NAME)",
                "SUPPORTED_PLATFORMS": "appletvos appletvsimulator", "TARGETED_DEVICE_FAMILY": "3",
                "LD_RUNPATH_SEARCH_PATHS": ["$(inherited)", "@executable_path/Frameworks"],
                "ENABLE_PREVIEWS": "YES", "SWIFT_EMIT_LOC_STRINGS": "NO",
                "ASSETCATALOG_COMPILER_APPICON_NAME": "TEABrand",
            }
        configurations.append(obj("config:" + owner + ":" + name, "XCBuildConfiguration", name=name, buildSettings=settings))
    return obj("configs:" + owner, "XCConfigurationList", buildConfigurations=configurations, defaultConfigurationIsVisible=0, defaultConfigurationName="Debug")


project_configs = configs("project")
app_configs = configs("app")
target = obj("target", "PBXNativeTarget", buildConfigurationList=app_configs, buildPhases=[source_phase, framework_phase, resource_phase],
             buildRules=[], dependencies=[], name="TeaTV", productName="TeaTV", productReference=product, productType="com.apple.product-type.application")
project = obj("project", "PBXProject", attributes={"BuildIndependentTargetsInParallel": "YES", "LastUpgradeCheck": "1600", "TargetAttributes": {target: {"CreatedOnToolsVersion": "16.0"}}},
              buildConfigurationList=project_configs, compatibilityVersion="Xcode 14.0", developmentRegion="ru", hasScannedForEncodings=0,
              knownRegions=["ru", "en", "Base"], mainGroup=main_group, productRefGroup=products, projectDirPath="", projectRoot="", targets=[target])
root = {"archiveVersion": 1, "classes": {}, "objectVersion": 56, "objects": objects, "rootObject": project}
destination = ROOT / "TeaTV.xcodeproj"
destination.mkdir(exist_ok=True)
(destination / "project.pbxproj").write_text("// !$*UTF8*$!\n" + encode(root) + "\n")
workspace = destination / "project.xcworkspace"
workspace.mkdir(exist_ok=True)
(workspace / "contents.xcworkspacedata").write_text('<?xml version="1.0" encoding="UTF-8"?>\n<Workspace version="1.0"><FileRef location="self:"/></Workspace>\n')

scheme = ET.Element("Scheme", LastUpgradeVersion="1600", version="1.7")


def buildable(parent):
    return ET.SubElement(parent, "BuildableReference", BuildableIdentifier="primary", BlueprintIdentifier=target, BuildableName="TeaTV.app", BlueprintName="TeaTV", ReferencedContainer="container:TeaTV.xcodeproj")


build = ET.SubElement(scheme, "BuildAction", parallelizeBuildables="YES", buildImplicitDependencies="YES")
entries = ET.SubElement(build, "BuildActionEntries")
entry = ET.SubElement(entries, "BuildActionEntry", buildForTesting="NO", buildForRunning="YES", buildForProfiling="YES", buildForArchiving="YES", buildForAnalyzing="YES")
buildable(entry)
launch = ET.SubElement(scheme, "LaunchAction", buildConfiguration="Debug", selectedDebuggerIdentifier="Xcode.DebuggerFoundation.Debugger.LLDB", selectedLauncherIdentifier="Xcode.IDEFoundation.Launcher.LLDB", launchStyle="0", useCustomWorkingDirectory="NO", ignoresPersistentStateOnLaunch="NO", debugDocumentVersioning="YES", debugServiceExtension="internal", allowLocationSimulation="NO")
buildable(ET.SubElement(launch, "BuildableProductRunnable", runnableDebuggingMode="0"))
profile = ET.SubElement(scheme, "ProfileAction", buildConfiguration="Release", shouldUseLaunchSchemeArgsEnv="YES", savedToolIdentifier="", useCustomWorkingDirectory="NO", debugDocumentVersioning="YES")
buildable(ET.SubElement(profile, "BuildableProductRunnable", runnableDebuggingMode="0"))
ET.SubElement(scheme, "AnalyzeAction", buildConfiguration="Debug")
ET.SubElement(scheme, "ArchiveAction", buildConfiguration="Release", revealArchiveInOrganizer="YES")
scheme_dir = destination / "xcshareddata/xcschemes"
scheme_dir.mkdir(parents=True, exist_ok=True)
ET.indent(scheme)
ET.ElementTree(scheme).write(scheme_dir / "TEA VPN TV Demo.xcscheme", encoding="utf-8", xml_declaration=True)
print(json.dumps({"target": target, "tvSources": len(source_files), "sharedCoreSources": len(shared_files), "resources": len(resources)}))
