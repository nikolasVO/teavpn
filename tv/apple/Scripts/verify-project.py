#!/usr/bin/env python3
"""Check file references and packaging metadata. This does not replace a tvOS build."""
from pathlib import Path
import json
import plistlib
import subprocess
import struct
import xml.etree.ElementTree as ET

root = Path(__file__).resolve().parents[1]
project_path = root / "TeaTV.xcodeproj/project.pbxproj"
project = json.loads(subprocess.check_output(["plutil", "-convert", "json", "-o", "-", str(project_path)], text=True))
objects = project["objects"]
count = 0
for value in objects.values():
    if value["isa"] == "PBXFileReference" and value["sourceTree"] == "SOURCE_ROOT":
        assert (root / value["path"]).exists(), value["path"]
        count += 1
assert len([value for value in objects.values() if value["isa"] == "PBXNativeTarget"]) == 1
for value in objects.values():
    if value["isa"] == "XCBuildConfiguration":
        settings = value["buildSettings"]
        if "SDKROOT" in settings:
            assert settings["SDKROOT"] == "appletvos" and settings["TVOS_DEPLOYMENT_TARGET"] == "17.0"
        if "PRODUCT_BUNDLE_IDENTIFIER" in settings:
            assert settings["TARGETED_DEVICE_FAMILY"] == "3" and settings["DEVELOPMENT_TEAM"] == ""
            assert "CODE_SIGN_ENTITLEMENTS" not in settings
            assert settings["ASSETCATALOG_COMPILER_APPICON_NAME"] == "TEABrand"
for path in ("Configuration/Info.plist", "Resources/PrivacyInfo.xcprivacy"):
    with (root / path).open("rb") as handle:
        assert isinstance(plistlib.load(handle), dict)
scheme = ET.parse(root / "TeaTV.xcodeproj/xcshareddata/xcschemes/TEA VPN TV Demo.xcscheme")
for reference in scheme.findall(".//BuildableReference"):
    assert objects[reference.attrib["BlueprintIdentifier"]]["isa"] == "PBXNativeTarget"

catalog = root / "Resources/TVAssets.xcassets"
brand = catalog / "TEABrand.brandassets"


def contents(folder):
    data = json.loads((folder / "Contents.json").read_text())
    assert data["info"]["version"] == 1
    return data


def png_metadata(path):
    data = path.read_bytes()
    assert data[:8] == b"\x89PNG\r\n\x1a\n" and data[12:16] == b"IHDR", path
    width, height, bits, colour_type = struct.unpack(">IIBB", data[16:26])
    assert bits == 8 and colour_type in (2, 6), path
    return width, height, colour_type


image_count = 0
contents(catalog)
assets = contents(brand)["assets"]
assert {(asset["role"], asset["size"]) for asset in assets} == {
    ("primary-app-icon", "400x240"), ("primary-app-icon", "1280x768"),
    ("top-shelf-image", "1920x720"), ("top-shelf-image-wide", "2320x720"),
}
for asset in assets:
    assert asset["idiom"] == "tv"
    width, height = map(int, asset["size"].split("x"))
    folder = brand / asset["filename"]
    if asset["role"] == "primary-app-icon":
        layers = contents(folder)["layers"]
        assert [item["filename"] for item in layers] == ["Mark.imagestacklayer", "Panel.imagestacklayer", "Background.imagestacklayer"]
        image_sets = [(folder / item["filename"] / "Content.imageset", index == len(layers) - 1) for index, item in enumerate(layers)]
        for item in layers:
            contents(folder / item["filename"])
    else:
        image_sets = [(folder, True)]
    for image_set, opaque in image_sets:
        images = contents(image_set)["images"]
        assert {image["scale"] for image in images} == ({"1x"} if width == 1280 else {"1x", "2x"})
        for image in images:
            assert image["idiom"] == "tv"
            scale = int(image["scale"][0])
            metadata = png_metadata(image_set / image["filename"])
            assert metadata == (width * scale, height * scale, 2 if opaque else 6), (image_set, metadata)
            image_count += 1
assert image_count == 13
print(f"PASS: {count} references, tvOS 17 target, shared core, scheme/plists and {image_count} branded PNGs with matching dimensions/alpha formats. tvOS SDK/build still required.")
