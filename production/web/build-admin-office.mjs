// Independent administration bundle, deployed under /admin/office/.
import { build } from 'esbuild';
import { createHash } from 'node:crypto';
import { mkdir, readFile, rm, writeFile } from 'node:fs/promises';
import { dirname, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

const here = dirname(fileURLToPath(import.meta.url));
const output = resolve(here, 'admin-office-build');
await rm(output, { recursive: true, force: true });
await mkdir(resolve(output, 'assets'), { recursive: true });
const result = await build({ absWorkingDir: here, entryPoints: ['admin-office/app.jsx'], bundle: true, write: false,
  minify: true, jsx: 'automatic', target: ['es2020'], legalComments: 'none',
  define: { 'process.env.NODE_ENV': '"production"' } });
const js = result.outputFiles.find(f => f.path.endsWith('.js') || f.path === '<stdout>').contents;
const css = await readFile(resolve(here, 'admin-office/style.css'));
const digest = value => createHash('sha256').update(value).digest('hex');
const files = { js: `office-${digest(js).slice(0, 16)}.js`, css: `office-${digest(css).slice(0, 16)}.css` };
const html = (await readFile(resolve(here, 'admin-office/index.html'), 'utf8'))
  .replace('assets/office.js', 'assets/' + files.js).replace('assets/office.css', 'assets/' + files.css);
await writeFile(resolve(output, 'index.html'), html);
await writeFile(resolve(output, 'assets', files.js), js);
await writeFile(resolve(output, 'assets', files.css), css);
await writeFile(resolve(output, 'build-manifest.json'), JSON.stringify({ route: '/admin/office/',
  files: { 'index.html': digest(html), ['assets/' + files.js]: digest(js), ['assets/' + files.css]: digest(css) } }, null, 2) + '\n');
console.log(JSON.stringify({ output, route: '/admin/office/', files }));
