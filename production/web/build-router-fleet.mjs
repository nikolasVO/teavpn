// Isolated sidecar: preserves the production site's existing main SPA and extras.
import { build } from 'esbuild';
import { createHash } from 'node:crypto';
import { mkdir, readFile, readdir, rm, writeFile } from 'node:fs/promises';
import { basename, dirname, relative, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

const here = dirname(fileURLToPath(import.meta.url));
const output = resolve(here, 'build-router-fleet');
const page = resolve(output, 'payload/web/admin/routers');
const prefix = '/admin/routers/assets/';
await rm(output, { recursive: true, force: true });
await mkdir(resolve(page, 'assets'), { recursive: true });
const result = await build({
  absWorkingDir: here, entryPoints: ['src/routerFleetEntry.jsx'], bundle: true,
  outdir: resolve(page, 'assets'), entryNames: 'router-fleet-[hash]', assetNames: 'router-fleet-[name]-[hash]',
  publicPath: prefix, metafile: true, minify: true, sourcemap: false, jsx: 'automatic',
  loader: { '.js': 'jsx', '.jsx': 'jsx', '.png': 'file', '.svg': 'file', '.woff': 'file', '.woff2': 'file' },
  alias: { '@': resolve(here, 'src') },
  define: { 'process.env.NODE_ENV': '"production"', 'process.env.REACT_APP_BACKEND_URL': '""' },
  drop: ['console'], legalComments: 'none',
});
const entry = Object.entries(result.metafile.outputs).find(([, metadata]) => metadata.entryPoint === 'src/routerFleetEntry.jsx');
if (!entry || !entry[1].cssBundle) throw new Error('Missing fleet JS/CSS entry');
const html = '<!doctype html><html lang="ru"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><meta name="robots" content="noindex,nofollow"><title>Роутеры · TeaVPN</title>'
  + `<link rel="stylesheet" href="${prefix}${basename(entry[1].cssBundle)}"><script defer src="${prefix}${basename(entry[0])}"></script>`
  + '</head><body><noscript>Для управления роутерами включите JavaScript.</noscript><div id="root"></div></body></html>\n';
await writeFile(resolve(page, 'index.html'), html);
const files = {};
for (const name of ['index.html', ...(await readdir(resolve(page, 'assets'))).map(name => 'assets/' + name)]) {
  const content = await readFile(resolve(page, name));
  files[`payload/web/admin/routers/${name}`] = { bytes: content.length, sha256: createHash('sha256').update(content).digest('hex') };
}
await writeFile(resolve(output, 'build-manifest.json'), JSON.stringify({
  route: '/admin/routers/', asset_prefix: prefix, built_at: new Date().toISOString(), deployment: 'isolated-sidecar', files,
}, null, 2) + '\n');
console.log(JSON.stringify({ output: relative(process.cwd(), output), route: '/admin/routers/', asset_prefix: prefix, files: Object.keys(files) }));
