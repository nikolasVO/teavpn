// Separate deployment unit for /router/activate/. Existing build/ stays intact.
import { build } from 'esbuild';
import { createHash } from 'node:crypto';
import { mkdir, readFile, readdir, rm, writeFile } from 'node:fs/promises';
import { basename, dirname, relative, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

const here = dirname(fileURLToPath(import.meta.url));
const output = resolve(here, 'router-activation-build');
const prefix = '/router/activate/assets/';
await rm(output, { recursive: true, force: true });
await mkdir(resolve(output, 'assets'), { recursive: true });
const result = await build({
  absWorkingDir: here, entryPoints: ['src/index.js'], bundle: true,
  outdir: resolve(output, 'assets'), entryNames: 'activation-[hash]', assetNames: '[name]-[hash]',
  publicPath: prefix, metafile: true, minify: true, sourcemap: false,
  jsx: 'automatic',
  loader: { '.js': 'jsx', '.jsx': 'jsx', '.png': 'file', '.svg': 'file', '.woff': 'file', '.woff2': 'file' },
  alias: { '@': resolve(here, 'src') },
  define: { 'process.env.NODE_ENV': '"production"', 'process.env.REACT_APP_BACKEND_URL': '""' },
  drop: ['console'], legalComments: 'none',
});
const entry = Object.entries(result.metafile.outputs).find(([, metadata]) => metadata.entryPoint === 'src/index.js');
if (!entry || !entry[1].cssBundle) throw new Error('Missing activation JS/CSS entry');
const html = (await readFile(resolve(here, 'public/index.html'), 'utf8'))
  .replace('/assets/app.js', prefix + basename(entry[0]))
  .replace('/assets/app.css', prefix + basename(entry[1].cssBundle));
if (html.includes('src="/assets/') || html.includes('href="/assets/')) throw new Error('Unrebased root asset');
await writeFile(resolve(output, 'index.html'), html);
const files = {};
for (const name of ['index.html', ...(await readdir(resolve(output, 'assets'))).map(name => 'assets/' + name)]) {
  const content = await readFile(resolve(output, name));
  files[name] = { bytes: content.length, sha256: createHash('sha256').update(content).digest('hex') };
}
await writeFile(resolve(output, 'build-manifest.json'), JSON.stringify({
  route: '/router/activate/', asset_prefix: prefix, built_at: new Date().toISOString(), files,
}, null, 2) + '\n');
console.log(JSON.stringify({ output: relative(process.cwd(), output), route: '/router/activate/', asset_prefix: prefix, files: Object.keys(files) }));
