// Additive sidecar: deploy alongside the live SPA; do not replace root assets.
import { build } from 'esbuild';
import { createHash } from 'node:crypto';
import { mkdir, readFile, rm, writeFile } from 'node:fs/promises';
import { dirname, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

const here = dirname(fileURLToPath(import.meta.url));
const output = resolve(here, 'admin-telegram-build');
await rm(output, { recursive: true, force: true });
await mkdir(resolve(output, 'assets'), { recursive: true });
const result = await build({ absWorkingDir: here, entryPoints: ['admin-telegram/app.mjs'], bundle: true,
  write: false, minify: true, sourcemap: false, target: ['es2020'], legalComments: 'none' });
const js = result.outputFiles[0].contents;
const css = await readFile(resolve(here, 'admin-telegram/style.css'));
const fingerprint = value => createHash('sha256').update(value).digest('hex').slice(0, 16);
const names = { js: 'admin-telegram-' + fingerprint(js) + '.js', css: 'admin-telegram-' + fingerprint(css) + '.css' };
const html = (await readFile(resolve(here, 'admin-telegram/index.html'), 'utf8'))
  .replace('/assets/admin-telegram.js', '/assets/' + names.js).replace('/assets/admin-telegram.css', '/assets/' + names.css);
const navigation = await readFile(resolve(here, 'admin-telegram-navigation.js'));
const navigationName = 'admin-telegram-navigation-' + fingerprint(navigation) + '.js';
await writeFile(resolve(output, 'index.html'), html);
await writeFile(resolve(output, 'assets', names.js), js);
await writeFile(resolve(output, 'assets', names.css), css);
await writeFile(resolve(output, navigationName), navigation);
console.log(JSON.stringify({ output, route: '/admin/telegram/', files: ['index.html', 'assets/' + names.js, 'assets/' + names.css],
  root_navigation: { path: '/admin/telegram/' + navigationName, tag: '<script defer src="/admin/telegram/' + navigationName + '" data-teavpn-admin-telegram-navigation></script>' } }, null, 2));
