import fs from 'node:fs/promises';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { execFileSync } from 'node:child_process';
import { createHash } from 'node:crypto';
import { packager } from '@electron/packager';
const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const pkg = JSON.parse(await fs.readFile(path.join(root, 'package.json'), 'utf8'));
const targets = [
  { platform: 'darwin', arch: 'x64', label: 'macOS-Intel' },
  { platform: 'darwin', arch: 'arm64', label: 'macOS-AppleSilicon' },
  { platform: 'win32', arch: 'x64', label: 'Windows-x64' },
  { platform: 'linux', arch: 'x64', label: 'Linux-x64' },
];
const args = process.argv.slice(2);
const get = key => args.includes(key) ? args[args.indexOf(key) + 1] : undefined;
const selected = args.includes('--all') ? targets : targets.filter(target => target.platform === (get('--platform') || process.platform) && target.arch === (get('--arch') || process.arch));
if (!selected.length) throw new Error('Supported targets: darwin x64/arm64, win32 x64, linux x64. Use --all or --platform <name> --arch <arch>.');
const stage = path.join(root, '.stage');
await fs.rm(stage, { recursive: true, force: true });
await fs.mkdir(stage, { recursive: true });
await fs.cp(path.join(root, 'dist'), path.join(stage, 'dist'), { recursive: true });
await fs.cp(path.join(root, 'electron'), path.join(stage, 'electron'), { recursive: true });
await fs.writeFile(path.join(stage, 'package.json'), JSON.stringify({ name: pkg.name, productName: pkg.productName, version: pkg.version, main: pkg.main, author: pkg.author, description: pkg.description, license: pkg.license }, null, 2));
const release = path.join(root, 'release');
await fs.mkdir(release, { recursive: true });
const artifacts = [];
for (const target of selected) {
  const icon = target.platform === 'darwin' ? path.join(root, 'icons/icon.icns') : target.platform === 'win32' ? path.join(root, 'icons/icon.ico') : path.join(root, 'public/icon.png');
  const paths = await packager({ dir: stage, name: 'TEA VPN', executableName: target.platform === 'linux' ? 'tea-vpn' : 'TEA VPN', platform: target.platform, arch: target.arch, electronVersion: pkg.devDependencies.electron, out: path.join(release, 'bundles'), overwrite: true, asar: true, prune: false, icon, appBundleId: 'app.teavpn.desktop.demo', appCategoryType: 'public.app-category.utilities', appCopyright: 'TEA VPN', win32metadata: { CompanyName: 'TEA VPN', FileDescription: 'TEA VPN — offline demo', ProductName: 'TEA VPN' } });
  const bundle = paths[0];
  if (target.platform === 'linux') {
    await fs.copyFile(path.join(root, 'scripts/install-linux.sh'), path.join(bundle, 'install-linux.sh'));
    await fs.chmod(path.join(bundle, 'install-linux.sh'), 0o755);
    await fs.copyFile(path.join(root, 'public/icon.png'), path.join(bundle, 'tea-vpn.png'));
  }
  const archiveName = `TEA-VPN-${pkg.version}-${target.label}${target.platform === 'linux' ? '.tar.gz' : '.zip'}`;
  const archive = path.join(release, archiveName);
  await fs.rm(archive, { force: true });
  if (target.platform === 'darwin' && process.platform === 'darwin') {
    execFileSync('ditto', ['-c', '-k', '--zlibCompressionLevel', '1', '--sequesterRsrc', '--keepParent', path.join(bundle, 'TEA VPN.app'), archive]);
  } else if (target.platform === 'linux') {
    execFileSync('tar', ['-czf', archive, '-C', path.dirname(bundle), path.basename(bundle)]);
  } else if (process.platform === 'win32') {
    execFileSync('powershell.exe', ['-NoProfile', '-Command', 'Compress-Archive -LiteralPath $env:TEA_ARCHIVE_SOURCE -DestinationPath $env:TEA_ARCHIVE_DESTINATION'], { env: { ...process.env, TEA_ARCHIVE_SOURCE: bundle, TEA_ARCHIVE_DESTINATION: archive } });
  } else {
    execFileSync('zip', ['-q', '-r', archive, path.basename(bundle)], { cwd: path.dirname(bundle) });
  }
  const data = await fs.readFile(archive);
  artifacts.push({ ...target, file: archiveName, bytes: data.length, sha256: createHash('sha256').update(data).digest('hex'), signed: false, launchedHere: false });
  console.log(`Created ${archiveName}`);
}
await fs.writeFile(path.join(release, 'manifest.json'), JSON.stringify({ version: pkg.version, mode: 'offline-demo', designSystem: 'ascii-terminal', generatedAt: new Date().toISOString(), artifacts }, null, 2) + '\n');
await fs.writeFile(path.join(release, 'SHA256SUMS'), artifacts.map(item => `${item.sha256}  ${item.file}`).join('\n') + '\n');
