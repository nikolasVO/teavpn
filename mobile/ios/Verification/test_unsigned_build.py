"""Exercise packaging and failures with fake Xcode tools; never build/install iOS."""
import hashlib
import json
import os
from pathlib import Path
import plistlib
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile


SOURCE = Path(__file__).resolve().parents[1] / "Scripts/build-device-unsigned.sh"


class UnsignedDeviceBuildTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="teavpn-build-test-")
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.ios = self.root / "ios"
        (self.ios / "Scripts").mkdir(parents=True)
        (self.ios / "TeaVPN.xcodeproj").mkdir()
        self.script = self.ios / "Scripts/build-device-unsigned.sh"
        shutil.copyfile(SOURCE, self.script)
        (self.ios / 'Scripts/fetch-vpn-core.py').write_text('pass\n')
        self.tools = self.root / "tools"
        self.tools.mkdir()
        self.args = self.root / "build-arguments.json"
        self.out = self.ios / "build/device-unsigned"
        self.env = dict(os.environ, PATH=str(self.tools) + os.pathsep + os.environ["PATH"],
                        TEST_ARGS=str(self.args), TEST_BIN=str(self.tools), GITHUB_SHA="a" * 40)
        self.fake("xcrun", """
import os, sys
args = sys.argv[1:]
if args == ['--find', 'xcodebuild']:
    print(os.environ['TEST_BIN'] + '/xcodebuild')
elif args == ['--sdk', 'iphoneos', '--show-sdk-path']:
    if os.environ.get('TEST_NO_SDK'): sys.exit(1)
    print('/fake/iPhoneOS.sdk')
elif args[:2] == ['lipo', '-archs']:
    print(os.environ.get('TEST_ARCHS', 'arm64'))
else:
    sys.exit('Unexpected xcrun invocation')
""")
        self.fake("xcodebuild", """
import json, os, pathlib, plistlib, sys
args = sys.argv[1:]
if args == ['-version']:
    print('Xcode 26.3\\nBuild version Synthetic')
    sys.exit(0)
pathlib.Path(os.environ['TEST_ARGS']).write_text(json.dumps(args))
if os.environ.get('TEST_BUILD_FAIL'): sys.exit(65)
derived = pathlib.Path(args[args.index('-derivedDataPath') + 1])
app = derived / 'Build/Products/Release-iphoneos/TeaVPN.app'
app.mkdir(parents=True)
info = {'DTPlatformName': os.environ.get('TEST_PLATFORM', 'iphoneos'),
        'CFBundleSupportedPlatforms': ['iPhoneOS'],
        'CFBundleIdentifier': 'app.teavpn.ios', 'CFBundleExecutable': 'TeaVPN'}
(app / 'Info.plist').write_bytes(plistlib.dumps(info))
(app / 'TeaVPN').write_bytes(b'Unsigned fixture executable')
if not os.environ.get('TEST_MISSING_EXTENSION'):
    extension = app / 'PlugIns/PacketTunnel.appex'
    extension.mkdir(parents=True)
    (extension / 'Info.plist').write_bytes(plistlib.dumps({'CFBundleIdentifier': 'app.teavpn.ios.PacketTunnel'}))
    (extension / 'PacketTunnel').write_bytes(b'Unsigned fixture provider')
if os.environ.get('TEST_SIGNED'): (app / '_CodeSignature').mkdir()
""")

    def fake(self, name, body):
        path = self.tools / name
        path.write_text("#!" + sys.executable + "\n" + body)
        path.chmod(0o700)

    def run_build(self, **changes):
        return subprocess.run(["bash", str(self.script)], env={**self.env, **changes},
                              capture_output=True, text=True, timeout=30)

    def test_device_unsigned_flags_and_real_payload_checksum(self):
        result = self.run_build()
        self.assertEqual(result.returncode, 0, result.stderr)
        arguments = json.loads(self.args.read_text())
        for key, expected in (("-scheme", "TeaVPN"), ("-configuration", "Release"),
                              ("-sdk", "iphoneos"), ("-destination", "generic/platform=iOS")):
            self.assertEqual(arguments[arguments.index(key) + 1], expected)
        for flag in ("ARCHS=arm64", "CODE_SIGNING_ALLOWED=NO", "CODE_SIGNING_REQUIRED=NO",
                     "CODE_SIGN_IDENTITY=", "DEVELOPMENT_TEAM="):
            self.assertIn(flag, arguments)
        self.assertNotIn("-allowProvisioningUpdates", arguments)
        ipa = self.out / "TeaVPN-unsigned.ipa"
        with zipfile.ZipFile(ipa) as archive:
            self.assertIn("Payload/TeaVPN.app/Info.plist", archive.namelist())
            self.assertIn("Payload/TeaVPN.app/TeaVPN", archive.namelist())
            self.assertIn("Payload/TeaVPN.app/PlugIns/PacketTunnel.appex/PacketTunnel", archive.namelist())
        self.assertEqual(self.out.joinpath("SHA256SUMS").read_text().split()[0],
                         hashlib.sha256(ipa.read_bytes()).hexdigest())
        self.assertIn("source_commit=" + "a" * 40, (self.out / "BUILD.txt").read_text())
        self.assertIn("has not been signed or installed", result.stdout)
        self.assertEqual(list(self.out.glob(".work.*")), [])

    def test_build_failure_never_reuses_or_packages_a_stale_ipa(self):
        self.out.mkdir(parents=True)
        (self.out / "TeaVPN-unsigned.ipa").write_text("stale")
        result = self.run_build(TEST_BUILD_FAIL="1")
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse((self.out / "TeaVPN-unsigned.ipa").exists())
        self.assertFalse((self.out / "SHA256SUMS").exists())
        self.assertTrue((self.out / "build.log").exists())

    def test_missing_sdk_stops_before_build(self):
        result = self.run_build(TEST_NO_SDK="1")
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse(self.args.exists())
        self.assertFalse((self.out / "TeaVPN-unsigned.ipa").exists())

    def test_simulator_or_wrong_architecture_or_signed_output_is_rejected(self):
        for changes in ({"TEST_PLATFORM": "iphonesimulator"}, {"TEST_ARCHS": "x86_64"},
                        {"TEST_SIGNED": "1"}, {"TEST_MISSING_EXTENSION": "1"}):
            with self.subTest(changes=changes):
                result = self.run_build(**changes)
                self.assertNotEqual(result.returncode, 0)
                self.assertFalse((self.out / "TeaVPN-unsigned.ipa").exists())
                self.assertFalse((self.out / "SHA256SUMS").exists())


if __name__ == "__main__":
    unittest.main()
