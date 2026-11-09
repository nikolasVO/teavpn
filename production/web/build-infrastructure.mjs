// Isolated sidecar: publish only this subtree, preserving the live root SPA.
import { build } from 'esbuild';
import { createHash } from 'node:crypto';
import { mkdir, readFile, readdir, rm, writeFile } from 'node:fs/promises';
import { basename, dirname, relative, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
const here = dirname(fileURLToPath(import.meta.url));
const output = resolve(here, 'build-infrastructure');
const page = resolve(output, 'payload/web/admin/infrastructure');
const prefix = '/admin/infrastructure/assets/';
await rm(output, { recursive: true, force: true });
await mkdir(resolve(page, 'assets'), { recursive: true });
const result = await build({ absWorkingDir: here, entryPoints: ['src/infrastructureEntry.jsx'], bundle: true, outdir: resolve(page, 'assets'), entryNames: 'infrastructure-[hash]', assetNames: 'infrastructure-[name]-[hash]', publicPath: prefix, metafile: true, minify: true, sourcemap: false, jsx: 'automatic', loader: { '.js':'jsx', '.jsx':'jsx', '.png':'file', '.svg':'file', '.woff':'file', '.woff2':'file' }, alias: { '@': resolve(here, 'src') }, define: { 'process.env.NODE_ENV':'"production"', 'process.env.REACT_APP_BACKEND_URL':'""' }, drop: ['console'], legalComments: 'none' });
const entry = Object.entries(result.metafile.outputs).find(([, metadata]) => metadata.entryPoint === 'src/infrastructureEntry.jsx');
if (!entry || !entry[1].cssBundle) throw new Error('Missing infrastructure JS/CSS entry');
const navigation = await readFile(resolve(here, 'infrastructure-navigation.js'));
const navigationName = 'infrastructure-navigation-' + createHash('sha256').update(navigation).digest('hex').slice(0,16) + '.js';
const html = '<!doctype html><html lang="ru"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><meta name="robots" content="noindex,nofollow"><meta name="referrer" content="no-referrer"><title>VPN Infrastructure · TeaVPN</title>' + `<link rel="stylesheet" href="${prefix}${basename(entry[1].cssBundle)}"><script defer src="${prefix}${basename(entry[0])}"></script>` + '</head><body><noscript>Для управления инфраструктурой включите JavaScript.</noscript><div id="root"></div></body></html>\n';
await writeFile(resolve(page, 'index.html'), html);
await writeFile(resolve(page, navigationName), navigation);
const files = {};
for (const name of ['index.html', navigationName, ...(await readdir(resolve(page,'assets'))).map(name => 'assets/' + name)]) {
  const content = await readFile(resolve(page,name));
  files[`payload/web/admin/infrastructure/${name}`] = { bytes: content.length, sha256: createHash('sha256').update(content).digest('hex') };
}
const manifest = { route: '/admin/infrastructure/', routes: ['/admin/infrastructure','/admin/infrastructure/'], asset_prefix: prefix, built_at: new Date().toISOString(), deployment: 'isolated-sidecar', files, root_navigation: { path: '/admin/infrastructure/' + navigationName, tag: '<script defer src="/admin/infrastructure/' + navigationName + '" data-teavpn-infrastructure-navigation></script>' } };
await writeFile(resolve(output,'build-manifest.json'), JSON.stringify(manifest,null,2) + '\n');
console.log(JSON.stringify({ output: relative(process.cwd(),output), ...manifest },null,2));
