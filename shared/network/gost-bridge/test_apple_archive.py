"""Exercise deployment checks against real Apple object files."""
from pathlib import Path
import platform
import subprocess
import tempfile
import unittest

from apple_archive import verify_archive


@unittest.skipUnless(platform.system() == 'Darwin', 'Requires Xcode object tools')
class AppleArchiveTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        (self.root / 'input.c').write_text('int tea_test(void) { return 1; }\n')

    def object(self, name, minimum, simulator=False):
        result = self.root / (name + '.o')
        sdk = 'iphonesimulator' if simulator else 'iphoneos'
        flag = '-mios-simulator-version-min=' if simulator else '-miphoneos-version-min='
        subprocess.run(['xcrun', '--sdk', sdk, 'clang', '-arch', 'arm64', flag + minimum,
                        '-c', str(self.root / 'input.c'), '-o', str(result)], check=True)
        return result

    def archive(self, *objects):
        result = self.root / 'test.a'
        subprocess.run(['xcrun', 'ar', 'rcs', str(result), *map(str, objects)], check=True)
        return result

    def test_device_objects_with_supported_minimum_pass(self):
        result = verify_archive(self.archive(self.object('current', '17.0')), 'ios-arm64')
        self.assertEqual(result['object_count'], 1)

    def test_one_newer_dependency_rejects_an_otherwise_valid_archive(self):
        archive = self.archive(self.object('current', '17.0'), self.object('old-cache', '26.2'))
        with self.assertRaises(ValueError):
            verify_archive(archive, 'ios-arm64')

    def test_simulator_cannot_be_packaged_as_a_device_library(self):
        archive = self.archive(self.object('simulator', '17.0', simulator=True))
        with self.assertRaises(ValueError):
            verify_archive(archive, 'ios-arm64')


if __name__ == '__main__':
    unittest.main()
