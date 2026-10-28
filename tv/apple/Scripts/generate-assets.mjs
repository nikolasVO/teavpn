#!/usr/bin/env node
/** Rasterize the existing TEA SVG into native tvOS layers; no downloaded artwork. */
import { readFile, writeFile, mkdir } from 'node:fs/promises';
import { dirname, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { createRequire } from 'node:module';

const root = resolve(dirname(fileURLToPath(import.meta.url)), '..');
const repository = resolve(root, '../..');
const require = createRequire(resolve(repository, 'desktop/package.json'));
const sharp = require('sharp');
const original = await readFile(resolve(repository, 'desktop/public/icon.svg'), 'utf8');
const mark = original.match(/<path\b[^>]*\bd="([^"]+)"[^>]*\bfill="([^"]+)"[^>]*\/>/);
const panel = original.match(/<rect\s+x="96"[^>]*\/>/);
const colors = [...original.matchAll(/\bfill="(#[A-Fa-f\d]{6})"/g)].map(match => match[1]);
if (!mark || !panel || colors.length < 3) throw new Error('The desktop SVG geometry changed; review the TV adaptation.');
const ink = colors[0];
const lime = colors[1];
const catalog = resolve(root, 'Resources/TVAssets.xcassets');
const brand = resolve(catalog, 'TEABrand.brandassets');
const info = { author: 'app.teavpn.tv.demo', version: 1 };
const json = async (folder, data) => {
  await mkdir(folder, { recursive: true });
  await writeFile(resolve(folder, 'Contents.json'), `${JSON.stringify({ ...data, info }, null, 2)}\n`);
};
const svg = (width, height, content) => `<svg xmlns="http://www.w3.org/2000/svg" width="${width}" height="${height}" viewBox="0 0 ${width} ${height}">${content}</svg>`;
const transform = (width, height) => {
  const scale = height * 0.72 / 832;
  return `translate(${width / 2 - 512 * scale} ${height / 2 - 512 * scale}) scale(${scale})`;
};
const layerSVG = (name, width, height) => svg(width, height,
  name === 'Background' ? `<rect width="${width}" height="${height}" fill="${ink}"/>` :
    `<g transform="${transform(width, height)}">${name === 'Panel' ? panel[0] : `<path d="${mark[1]}" fill="${mark[2]}"/>`}</g>`);
async function png(destination, source, opaque) {
  let pipeline = sharp(Buffer.from(source)).toColourspace('srgb');
  pipeline = opaque ? pipeline.removeAlpha() : pipeline.ensureAlpha();
  await pipeline.png({ compressionLevel: 9, palette: false }).toFile(destination);
  const statistics = await sharp(destination).stats();
  if (opaque !== statistics.isOpaque) throw new Error(`Unexpected alpha in ${destination}`);
}

await json(catalog, {});
await json(brand, { assets: [
  { size: '400x240', idiom: 'tv', filename: 'AppIcon.imagestack', role: 'primary-app-icon' },
  { size: '1280x768', idiom: 'tv', filename: 'AppStoreIcon.imagestack', role: 'primary-app-icon' },
  { size: '1920x720', idiom: 'tv', filename: 'TopShelf.imageset', role: 'top-shelf-image' },
  { size: '2320x720', idiom: 'tv', filename: 'TopShelfWide.imageset', role: 'top-shelf-image-wide' },
] });

// Stack order is front to back. Only the last layer fills the unmasked canvas.
const layerNames = ['Mark', 'Panel', 'Background'];
for (const [name, width, height, scales] of [['AppIcon', 400, 240, [1, 2]], ['AppStoreIcon', 1280, 768, [1]]]) {
  const stack = resolve(brand, `${name}.imagestack`);
  await json(stack, { layers: layerNames.map(layer => ({ filename: `${layer}.imagestacklayer` })) });
  for (const layer of layerNames) {
    const folder = resolve(stack, `${layer}.imagestacklayer`);
    const content = resolve(folder, 'Content.imageset');
    await json(folder, {});
    await json(content, { images: scales.map(scale => ({ idiom: 'tv', scale: `${scale}x`, filename: `${layer}@${scale}x.png` })) });
    for (const scale of scales) await png(resolve(content, `${layer}@${scale}x.png`), layerSVG(layer, width * scale, height * scale), layer === 'Background');
  }
}

function shelfSVG(width, height) {
  const center = width / 2;
  const logoScale = 280 / 832;
  return svg(width, height, `<defs><radialGradient id="glow"><stop stop-color="${lime}" stop-opacity="0.13"/><stop offset="1" stop-color="${ink}" stop-opacity="0"/></radialGradient></defs>
    <rect width="${width}" height="${height}" fill="${ink}"/>
    <ellipse cx="${center}" cy="360" rx="880" ry="520" fill="url(#glow)"/>
    <g transform="translate(${center - 330 - 512 * logoScale} ${360 - 512 * logoScale}) scale(${logoScale})">${panel[0]}<path d="${mark[1]}" fill="${mark[2]}"/></g>
    <text x="${center - 120}" y="359" fill="#F4F6F0" font-family="Arial, Helvetica, sans-serif" font-size="104" font-weight="700" letter-spacing="3">TEA VPN</text>
    <text x="${center - 115}" y="423" fill="${lime}" font-family="Arial, Helvetica, sans-serif" font-size="27" font-weight="600" letter-spacing="8">TV · OFFLINE PREVIEW</text>`);
}
for (const [name, width] of [['TopShelf', 1920], ['TopShelfWide', 2320]]) {
  const folder = resolve(brand, `${name}.imageset`);
  await json(folder, { images: [1, 2].map(scale => ({ idiom: 'tv', scale: `${scale}x`, filename: `${name}@${scale}x.png` })) });
  for (const scale of [1, 2]) {
    const source = Buffer.from(shelfSVG(width, 720));
    await sharp(source, { density: 72 * scale }).resize(width * scale, 720 * scale).toColourspace('srgb').removeAlpha()
      .png({ compressionLevel: 9, palette: false }).toFile(resolve(folder, `${name}@${scale}x.png`));
  }
}

// Review images live outside the asset catalog, so they cannot become duplicate resources.
const preview = resolve(root, 'Design/Previews');
await mkdir(preview, { recursive: true });
await sharp(Buffer.from(layerSVG('Background', 800, 480)))
  .composite(['Panel', 'Mark'].map(name => ({ input: Buffer.from(layerSVG(name, 800, 480)) })))
  .removeAlpha().png().toFile(resolve(preview, 'app-icon.png'));
await sharp(resolve(brand, 'TopShelfWide.imageset/TopShelfWide@1x.png')).resize(1160, 360).png().toFile(resolve(preview, 'top-shelf.png'));
console.log('Generated 13 tvOS PNG resources from desktop/public/icon.svg, layered brand catalog and 2 review previews.');
