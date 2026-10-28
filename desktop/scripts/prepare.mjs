import fs from 'node:fs/promises';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const config = JSON.parse(await fs.readFile(path.join(root, '../config/public.json'), 'utf8'));
const { website_url, support_username, privacy_url, terms_url } = config;
await fs.writeFile(path.join(root, 'electron/public-config.json'), JSON.stringify({website_url, support_username, privacy_url, terms_url}, null, 2) + '\n');
console.log('Desktop public links synchronized. No server credentials included.');
