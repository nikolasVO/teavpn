/** Reproducible launch artwork, all local SVG geometry; sharp is shared with desktop. */
import { writeFile } from 'node:fs/promises';
import { dirname, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { createRequire } from 'node:module';
const repository = resolve(dirname(fileURLToPath(import.meta.url)), '../../..');
const require = createRequire(resolve(repository, 'desktop/package.json'));
const sharp = require('sharp');
const cup = '<path d="M8 24h27v10c0 7-5 10-13 10S8 41 8 34V24Zm27 2h4a6 6 0 0 1 0 12h-6M3 46h37M21 19c-8-7 7-8 0-15M28 20c-5-5 5-6 0-11" fill="none" stroke="#9FB98B" stroke-width="1.4" stroke-linecap="round" stroke-linejoin="round"/>';
const icon = `<svg xmlns="http://www.w3.org/2000/svg" width="512" height="512" viewBox="0 0 64 64"><rect width="64" height="64" fill="#050807"/><rect x="3" y="3" width="58" height="58" rx="3" fill="none" stroke="#35453B" stroke-width=".4" stroke-dasharray=".8 1.3"/><g transform="translate(9 6)">${cup}</g></svg>`;
const output = resolve(repository, 'tv/web/public');
await writeFile(resolve(output,'icon.svg'), icon);
for(const size of [80,117,130,512]) await sharp(Buffer.from(icon)).resize(size,size).png().toFile(resolve(output,size===512?'icon.png':`icon-${size}.png`));
await sharp(Buffer.from(icon)).resize(192,192).png().toFile(resolve(repository,'mobile/android/tv/src/main/res/drawable-xxxhdpi/ic_launcher.png'));
const banner = `<svg xmlns="http://www.w3.org/2000/svg" width="320" height="180" viewBox="0 0 320 180"><rect width="320" height="180" fill="#050807"/><g transform="translate(30 45) scale(1.6)">${cup}</g><text x="120" y="88" fill="#E8ECE8" font-family="Menlo,Consolas,monospace" font-size="25">TeaVPN</text><text x="122" y="117" fill="#9FB98B" font-family="Menlo,Consolas,monospace" font-size="12">[ TV · DEMO ]</text><path d="M120 130h170" stroke="#35453B" stroke-dasharray="2 4"/></svg>`;
await sharp(Buffer.from(banner)).png().toFile(resolve(repository,'mobile/android/tv/src/main/res/drawable-xhdpi/tv_banner.png'));
console.log('Generated web/Android TV terminal cup icons and TV banner.');
