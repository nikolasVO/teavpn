#!/usr/bin/env node
/** Rasterize the terminal cup mark into native tvOS layers; no downloaded artwork. */
import { readFile, writeFile, mkdir } from 'node:fs/promises';
import { dirname, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { createRequire } from 'node:module';

const root = resolve(dirname(fileURLToPath(import.meta.url)), '..');
const repository = resolve(root, '../..');
const require = createRequire(resolve(repository, 'desktop/package.json'));
const sharp = require('sharp');
const ink = '#050807';
const lime = '#9FB98B';
const cupPath = 'M250 450H700V630Q700 800 475 800Q250 800 250 630ZM700 480H770Q860 480 860 570Q860 690 690 690M170 850H790M450 360C330 250 540 230 450 110M570 380C490 300 640 280 580 190';
const cup = `<path d="${cupPath}" fill="none" stroke="${lime}" stroke-width="18" stroke-linecap="round" stroke-linejoin="round"/>`;
const panel = '<rect x="96" y="96" width="832" height="832" rx="40" fill="none" stroke="#35453B" stroke-width="3" stroke-dasharray="7 11"/>';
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
    `<g transform="${transform(width, height)}">${name === 'Panel' ? panel : cup}</g>`);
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
  return svg(width, height, `<rect width="${width}" height="${height}" fill="${ink}"/>
    <g transform="translate(${center - 330 - 512 * logoScale} ${360 - 512 * logoScale}) scale(${logoScale})">${cup}</g>
    <path d="M${center-100} 468H${center+520}" stroke="#35453B" stroke-width="2" stroke-dasharray="4 8"/>
    <text x="${center - 120}" y="359" fill="#E8ECE8" font-family="Menlo, Consolas, monospace" font-size="96" font-weight="400">TeaVPN</text>
    <text x="${center - 115}" y="423" fill="${lime}" font-family="Menlo, Consolas, monospace" font-size="27" letter-spacing="4">[ TV · LOCAL DEMO ]</text>`);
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
console.log('Generated 13 tvOS PNG resources from the local terminal cup geometry, layered brand catalog and 2 review previews.');
