#!/usr/bin/env python3
"""Build the same pinned native transport for Linux, Apple and Android.

Source archives must be provided explicitly. All generated inputs and outputs
belong in ignored artifacts/, never in the application source directories.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import platform
import shutil
import subprocess
import tarfile

from apple_archive import MINIMUM_IOS, verify_archive

SOURCE = Path(__file__).resolve().parent
TARGETS = ('linux', 'macos', 'ios-arm64', 'ios-simulator-arm64', 'ios-simulator-x86_64',
           'android-arm64-v8a', 'android-armeabi-v7a', 'android-x86', 'android-x86_64')


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def run(args, cwd, env):
    subprocess.run([str(x) for x in args], cwd=cwd, env=env, check=True)


def extract(archive, destination, entry):
    if sha(archive) != entry['sha256']:
        raise ValueError('Pinned source checksum mismatch')
    with tarfile.open(archive) as stream:
        root = entry['upstream'].rsplit('/', 1)[-1] + '-' + entry['commit']
        members = stream.getmembers()
        for item in members:
            if (not (item.name == root or item.name.startswith(root + '/'))
                    or not (item.isdir() or item.isfile())
                    or not (destination.parent / item.name).resolve().is_relative_to(destination.parent)):
                raise ValueError('Unexpected source archive member')
        stream.extractall(destination.parent)
    (destination.parent / root).rename(destination)


def build(args):
    lock = json.loads((SOURCE / 'core-lock.json').read_text())
    work = args.work.resolve()
    work.mkdir(parents=True, exist_ok=args.resume)
    if not args.resume:
        for name in ('openssl', 'engine', 'libprov'):
            extract(args.archives.resolve() / (name + '.tar.gz'), work / name, lock[name])
    openssl, engine, prefix = work / 'openssl', work / 'engine', work / 'prefix'
    if not args.resume:
        (engine / 'libprov').rmdir(); (work / 'libprov').rename(engine / 'libprov')
    env = os.environ.copy()
    patch = SOURCE / lock['patch']['file']
    if sha(patch) != lock['patch']['sha256']:
        raise ValueError('GOST compatibility patch checksum mismatch')
    # An isolated Git directory prevents git apply from silently skipping files
    # when the generated sources are nested in the parent application checkout.
    if not args.resume:
        run(['git', 'init', '-q'], openssl, env)
        run(['git', 'apply', '-p1', patch], openssl, env)
    else:
        # A resumed build must still contain every patched source byte. Generated
        # object/core-name tables are rebuilt from those sources by make update.
        expected = {}
        for segment in patch.read_text().split('--- a/')[1:]:
            name = segment.split('\n', 1)[0]
            expected[name] = sha(openssl / name)
        manifest_path = work / 'patched-sources.json'
        if not manifest_path.exists() or json.loads(manifest_path.read_text()) != expected:
            raise ValueError('Resume requires the recorded patched-source checksums')
    provider_cmake = engine / 'cmake/provider.cmake'
    original = provider_cmake.read_text()
    if not args.resume:
        if original.count('add_library(lib_gost_prov SHARED') != 1:
            raise ValueError('Unexpected upstream provider build definition')
        provider_cmake.write_text(original.replace('add_library(lib_gost_prov SHARED', 'add_library(lib_gost_prov STATIC'))
        (work / 'patched-sources.json').write_text(json.dumps({segment.split('\n', 1)[0]:
            sha(openssl / segment.split('\n', 1)[0]) for segment in patch.read_text().split('--- a/')[1:]}, sort_keys=True))
    # This is a private combined archive, not an installed CMake package. Static
    # targets otherwise make upstream's shared-provider export set incomplete.
    provider_text = provider_cmake.read_text()
    provider_cmake.write_text(provider_text.split('\ninstall(TARGETS gost_prov EXPORT GostProviderConfig', 1)[0] + '\n')
    cmake_root = engine / 'CMakeLists.txt'
    cmake_root.write_text(cmake_root.read_text().replace('install(TARGETS gostsum gost12sum RUNTIME DESTINATION ${CMAKE_INSTALL_BINDIR})',
        '# No executable installation for the private mobile archive.'))
    cmake = [args.cmake, '-S', engine, '-B', work / 'provider-build',
             '-DOPENSSL_ROOT_DIR=' + str(prefix), '-DOPENSSL_USE_STATIC_LIBS=TRUE',
             '-DOPENSSL_INCLUDE_DIR=' + str(prefix / 'include'),
             '-DOPENSSL_CRYPTO_LIBRARY=' + str(prefix / 'lib/libcrypto.a'),
             '-DOPENSSL_SSL_LIBRARY=' + str(prefix / 'lib/libssl.a'),
             '-DOPENSSL_ENGINES_DIR=' + str(prefix / 'lib/engines-3'),
             '-DCMAKE_POSITION_INDEPENDENT_CODE=ON', '-DCMAKE_BUILD_TYPE=Release',
             '-DRELAXED_ALIGNMENT_EXITCODE=1', '-DRELAXED_ALIGNMENT_EXITCODE__TRYRUN_OUTPUT=',
             '-DADDCARRY_U64_EXITCODE=1', '-DADDCARRY_U64_EXITCODE__TRYRUN_OUTPUT=',
             '-DGOST_BUILD_ENGINE=OFF', '-DGOST_BUILD_PROVIDER=ON', '-DTLS13_PATCHED_OPENSSL=1']
    compiler = [args.cc]
    compiler_flags = ['-fPIC']
    openssl_flags = ['-fPIC']
    link_flags = ['-lpthread', '-ldl'] if args.target == 'linux' else ['-lpthread']
    if args.target in ('macos', 'ios-arm64', 'ios-simulator-arm64', 'ios-simulator-x86_64'):
        if platform.system() != 'Darwin':
            raise ValueError('Apple targets require macOS and Xcode SDKs')
        sdk = 'macosx' if args.target == 'macos' else ('iphonesimulator' if 'simulator' in args.target else 'iphoneos')
        arch = platform.machine() if args.target == 'macos' else args.target.rsplit('-', 1)[-1]
        sdkpath = subprocess.check_output(['xcrun', '--sdk', sdk, '--show-sdk-path'], text=True).strip()
        compiler = ['xcrun', '--sdk', sdk, 'clang']
        compiler_flags += ['-arch', arch, '-isysroot', sdkpath]
        if sdk != 'macosx':
            minimum_flag = ('-mios-simulator-version-min=' if sdk == 'iphonesimulator'
                            else '-miphoneos-version-min=') + MINIMUM_IOS
            compiler_flags.append(minimum_flag)
            openssl_flags.append(minimum_flag)
            env['IPHONEOS_DEPLOYMENT_TARGET'] = MINIMUM_IOS
        configure = ('darwin64-' + ('arm64' if arch == 'arm64' else 'x86_64') + '-cc') if args.target == 'macos' else (
            'ios64-xcrun' if sdk == 'iphoneos' else 'iossimulator-' + arch + '-xcrun')
        env['CROSS_TOP'] = str(Path(sdkpath).parents[1])
        env['CROSS_SDK'] = Path(sdkpath).name
        env['SDKROOT'] = sdkpath
        env['CC'] = ' '.join(compiler)
        cmake += ['-DCMAKE_OSX_SYSROOT=' + sdkpath, '-DCMAKE_OSX_ARCHITECTURES=' + arch]
        if sdk != 'macosx':
            cmake += ['-DCMAKE_SYSTEM_NAME=iOS', '-DCMAKE_OSX_DEPLOYMENT_TARGET=' + MINIMUM_IOS]
    elif args.target.startswith('android-'):
        if not args.ndk:
            raise ValueError('Android targets require --ndk with an installed NDK')
        ndk = args.ndk.resolve()
        abi = args.target.removeprefix('android-')
        arch, triple = {'arm64-v8a': ('arm64', 'aarch64-linux-android'),
                        'armeabi-v7a': ('arm', 'armv7a-linux-androideabi'),
                        'x86': ('x86', 'i686-linux-android'), 'x86_64': ('x86_64', 'x86_64-linux-android')}[abi]
        host = 'darwin-x86_64' if platform.system() == 'Darwin' else 'linux-x86_64'
        tools = ndk / 'toolchains/llvm/prebuilt' / host / 'bin'
        env['ANDROID_NDK_ROOT'] = str(ndk)
        env['PATH'] = str(tools) + os.pathsep + env['PATH']
        configure = 'android-' + arch
        compiler = [str(tools / (triple + '26-clang'))]
        cmake += ['-DCMAKE_TOOLCHAIN_FILE=' + str(ndk / 'build/cmake/android.toolchain.cmake'),
                  '-DANDROID_ABI=' + abi, '-DANDROID_PLATFORM=android-26']
        link_flags = ['-llog', '-ldl']
    else:
        configure = 'linux-x86_64' if platform.machine() in ('x86_64', 'amd64') else 'linux-aarch64'
    rebuild_openssl = not args.resume
    if args.resume and args.target.startswith('ios-'):
        recorded_flags = next((line for line in (openssl / 'Makefile').read_text().splitlines()
                               if line.startswith('CFLAGS=')), '')
        if minimum_flag not in recorded_flags.split():
            # Old --resume builds retained OpenSSL objects targeting the SDK's
            # default OS version. Clean them before changing the compiler flags.
            run(['make', '-s', 'clean'], openssl, env)
            rebuild_openssl = True
    if rebuild_openssl:
        run(['./Configure', configure, 'no-shared', 'no-tests', 'no-module', 'no-dso',
             '--prefix=' + str(prefix), '--libdir=lib', *openssl_flags], openssl, env)
        run(['make', '-s', 'update'], openssl, env)
        run(['make', '-s', '-j' + str(args.jobs), 'build_sw'], openssl, env)
        run(['make', '-s', 'install_sw'], openssl, env)
        (work / 'patched-sources.json').write_text(json.dumps({segment.split('\n', 1)[0]:
            sha(openssl / segment.split('\n', 1)[0]) for segment in patch.read_text().split('--- a/')[1:]}, sort_keys=True))
    run(cmake, work, env)
    run([args.cmake, '--build', work / 'provider-build', '--target', 'lib_gost_prov', '-j' + str(args.jobs)], work, env)
    object_file = work / 'bridge.o'
    run([*compiler, *compiler_flags, '-std=c11', '-O2', '-Wall', '-Wextra', '-Werror',
         '-DTEA_GOST_BUILTIN', '-I' + str(prefix / 'include'), '-c', SOURCE / 'bridge.c', '-o', object_file], work, env)
    archives = sorted((work / 'provider-build').rglob('*.a')) + [prefix / 'lib/libssl.a', prefix / 'lib/libcrypto.a']
    # Only the explicitly built provider and its dependencies are linked. The
    # upstream test helpers have their own duplicate implementations.
    allowed = {'libgostprov.a', 'libgost_core.a', 'libgost89.a', 'libgosthash.a',
               'libgosthash2012.a', 'libgosttls12additional.a', 'libgost_err.a', 'libprov.a',
               'libssl.a', 'libcrypto.a'}
    archives = [p for p in archives if p.name in allowed]
    output = work / 'libTeaGOST.a'
    if platform.system() == 'Darwin' and not args.target.startswith('android-'):
        run(['xcrun', 'libtool', '-static', '-o', output, object_file, *archives], work, env)
    else:
        # GNU/LLVM ar MRI merges complete archives without dropping cyclic dependencies.
        ar = str(Path(compiler[0]).with_name('llvm-ar')) if args.target.startswith('android-') else 'ar'
        script = 'CREATE ' + str(output) + '\nADDMOD ' + str(object_file) + '\n' + ''.join('ADDLIB ' + str(p) + '\n' for p in archives) + 'SAVE\nEND\n'
        subprocess.run([ar, '-M'], input=script, text=True, env=env, check=True)
    if args.target in ('linux', 'macos'):
        run([*compiler, *compiler_flags, '-O2', '-I' + str(prefix / 'include'), SOURCE / 'main.c',
             output, *link_flags, '-o', work / 'tea-gost'], work, env)
    metadata = {'target': args.target, 'openssl': lock['openssl'], 'source_lock_sha256': sha(SOURCE / 'core-lock.json'),
                'source_sha256': {name: sha(SOURCE / name) for name in ('bridge.c', 'bridge.h', 'main.c', 'build.py')},
                'artifact_sha256': sha(output), 'provider_builtin': True}
    if args.target.startswith('ios-'):
        metadata['apple_deployment'] = verify_archive(output, args.target)
        metadata['apple_verifier_sha256'] = sha(SOURCE / 'apple_archive.py')
    (work / 'build.json').write_text(json.dumps(metadata, indent=2) + '\n')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--target', choices=TARGETS, required=True)
    parser.add_argument('--archives', type=Path, required=True)
    parser.add_argument('--work', type=Path, required=True)
    parser.add_argument('--ndk', type=Path)
    parser.add_argument('--cmake', default='cmake'); parser.add_argument('--cc', default='cc')
    parser.add_argument('--jobs', type=int, default=4)
    parser.add_argument('--resume', action='store_true', help='Resume provider/link stage after a completed OpenSSL install')
    args = parser.parse_args()
    if not 1 <= args.jobs <= 16: parser.error('Use 1..16 build jobs')
    build(args)


if __name__ == '__main__':
    main()
