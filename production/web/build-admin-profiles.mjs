// Add a standalone admin page without replacing the deployed storefront or SPA.
import { build } from 'esbuild';
import { createHash } from 'node:crypto';
import { mkdir, readFile, rm, writeFile } from 'node:fs/promises';
import { dirname, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

const here = dirname(fileURLToPath(import.meta.url));
const output = resolve(here, 'admin-profiles-build');
await rm(output, { recursive: true, force: true });
await mkdir(resolve(output, 'assets'), { recursive: true });
const result = await build({ absWorkingDir: here, entryPoints: ['admin-profiles/app.mjs'], bundle: true,
  write: false, minify: true, sourcemap: false, target: ['es2020'], legalComments: 'none' });
const js = result.outputFiles[0].contents;
const css = await readFile(resolve(here, 'admin-profiles/style.css'));
const fingerprint = value => createHash('sha256').update(value).digest('hex').slice(0, 16);
const names = { js: `profiles-${fingerprint(js)}.js`, css: `profiles-${fingerprint(css)}.css` };
const html = (await readFile(resolve(here, 'admin-profiles/index.html'), 'utf8'))
  .replace('assets/profiles.js', 'assets/' + names.js).replace('assets/profiles.css', 'assets/' + names.css);
await writeFile(resolve(output, 'index.html'), html);
await writeFile(resolve(output, 'assets', names.js), js);
await writeFile(resolve(output, 'assets', names.css), css);
console.log(JSON.stringify({ output, route: '/admin/profiles/', files: ['index.html', 'assets/' + names.js, 'assets/' + names.css] }));
