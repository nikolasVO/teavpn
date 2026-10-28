import fs from 'node:fs/promises';
import path from 'node:path';
import { execFileSync } from 'node:child_process';
import sharp from 'sharp';
const source = new URL('../public/icon.svg', import.meta.url);
const folder = new URL('../icons/', import.meta.url);
await fs.mkdir(folder, { recursive: true });
await sharp(await fs.readFile(source)).resize(512).png().toFile(new URL('../public/icon.png', import.meta.url).pathname);
const sizes = [16, 32, 48, 64, 128, 256];
const images = await Promise.all(sizes.map(size => sharp(source.pathname).resize(size).png().toBuffer()));
const header = Buffer.alloc(6 + sizes.length * 16);
header.writeUInt16LE(1, 2); header.writeUInt16LE(sizes.length, 4);
let offset = header.length;
for (let i = 0; i < sizes.length; i++) {
  const entry = 6 + i * 16;
  header[entry] = header[entry + 1] = sizes[i] === 256 ? 0 : sizes[i];
  header.writeUInt16LE(1, entry + 4); header.writeUInt16LE(32, entry + 6);
  header.writeUInt32LE(images[i].length, entry + 8); header.writeUInt32LE(offset, entry + 12);
  offset += images[i].length;
}
await fs.writeFile(new URL('icon.ico', folder), Buffer.concat([header, ...images]));
if (process.platform === 'darwin') {
  const iconset = new URL('app.iconset/', folder);
  await fs.mkdir(iconset, { recursive: true });
  for (const size of [16, 32, 128, 256, 512]) {
    for (const scale of [1, 2]) await sharp(source.pathname).resize(size * scale).png().toFile(path.join(iconset.pathname, `icon_${size}x${size}${scale === 2 ? '@2x' : ''}.png`));
  }
  execFileSync('iconutil', ['-c', 'icns', iconset.pathname, '-o', new URL('icon.icns', folder).pathname]);
  await fs.rm(iconset, { recursive: true });
}
console.log('Desktop icons generated from local vector artwork.');
