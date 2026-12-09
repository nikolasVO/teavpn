// Local static UI with same-origin API forwarding. Never loads .env files.
import http from 'node:http';
import https from 'node:https';
import { readFile } from 'node:fs/promises';
import { dirname, resolve, sep } from 'node:path';
import { fileURLToPath } from 'node:url';

const here = dirname(fileURLToPath(import.meta.url));
const root = resolve(here, 'admin-office-build');
const target = new URL(process.env.TEAVPN_ADMIN_API_ORIGIN || 'http://127.0.0.1:8001');
if (!['http:', 'https:'].includes(target.protocol) || target.username || target.password || target.pathname !== '/' || target.search || target.hash) {
  throw new Error('TEAVPN_ADMIN_API_ORIGIN must be an HTTP(S) origin without credentials or a path');
}
const port = Number(process.env.TEAVPN_ADMIN_PORT || 3011);
if (!Number.isInteger(port) || port < 1024 || port > 65535) throw new Error('Invalid TEAVPN_ADMIN_PORT');
await readFile(resolve(root, 'index.html'));
const server = http.createServer(async (req, res) => {
  const url = new URL(req.url, 'http://127.0.0.1');
  if (url.pathname.startsWith('/api/')) {
    const transport = target.protocol === 'https:' ? https : http;
    const headers = { ...req.headers, host: target.host };
    delete headers.connection;
    const upstream = transport.request(new URL(url.pathname + url.search, target), { method: req.method, headers, timeout: 45000 }, reply => {
      res.writeHead(reply.statusCode, { ...reply.headers, 'cache-control': 'no-store' }); reply.pipe(res);
    });
    upstream.on('timeout', () => upstream.destroy());
    upstream.on('error', () => { if (!res.headersSent) res.writeHead(502, { 'content-type': 'application/json', 'cache-control': 'no-store' }); res.end(JSON.stringify({ detail: 'Локальный API недоступен. Запустите backend или укажите TEAVPN_ADMIN_API_ORIGIN.' })); });
    req.pipe(upstream); return;
  }
  if (url.pathname === '/' || url.pathname === '/admin/office') { res.writeHead(302, { location: '/admin/office/' }); res.end(); return; }
  if (!url.pathname.startsWith('/admin/office/')) { res.writeHead(404); res.end(); return; }
  let relative;
  try { relative = decodeURIComponent(url.pathname.slice('/admin/office/'.length)); } catch { res.writeHead(400); res.end(); return; }
  const file = resolve(root, relative || 'index.html');
  if (!file.startsWith(root + sep) || file.includes('\0')) { res.writeHead(404); res.end(); return; }
  try {
    const content = await readFile(file);
    const type = file.endsWith('.js') ? 'text/javascript' : file.endsWith('.css') ? 'text/css' : 'text/html; charset=utf-8';
    res.writeHead(200, { 'content-type': type, 'cache-control': 'no-store', 'x-content-type-options': 'nosniff' }); res.end(content);
  } catch { res.writeHead(404); res.end(); }
});
server.listen(port, '127.0.0.1', () => console.log(`Local: http://127.0.0.1:${port}/admin/office/ (API: ${target.origin})`));
for (const signal of ['SIGINT', 'SIGTERM']) process.on(signal, () => server.close(() => process.exit(0)));
