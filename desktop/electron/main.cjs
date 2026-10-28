'use strict';
const { app, BrowserWindow, ipcMain, Menu, net, protocol, screen, session, shell } = require('electron');
const fs = require('node:fs');
const path = require('node:path');
const { pathToFileURL } = require('node:url');
const { APP_URL, isAppURL, resolveResource, externalURL } = require('./security.cjs');
const config = require('./public-config.json');

if (process.env.TEA_PROFILE_DIR) app.setPath('userData', path.resolve(process.env.TEA_PROFILE_DIR));
app.setName('TEA VPN');
protocol.registerSchemesAsPrivileged([{ scheme: 'tea', privileges: { standard: true, secure: true, supportFetchAPI: true, stream: true } }]);
const csp = "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; font-src 'self'; connect-src 'none'; object-src 'none'; base-uri 'none'; form-action 'none'; frame-src 'none'; frame-ancestors 'none'";
let window;
function windowOptions() {
  const defaults = { width: 1220, height: 820, minWidth: 800, minHeight: 560 };
  try {
    const saved = JSON.parse(fs.readFileSync(path.join(app.getPath('userData'), 'window.json'), 'utf8'));
    if (![saved.x, saved.y, saved.width, saved.height].every(Number.isFinite)) return defaults;
    const display = screen.getAllDisplays().find(({ workArea: a }) => saved.x >= a.x && saved.y >= a.y && saved.x < a.x + a.width - 100 && saved.y < a.y + a.height - 100);
    if (!display) return defaults;
    const a = display.workArea;
    const width = Math.min(Math.max(saved.width, 800), a.width);
    const height = Math.min(Math.max(saved.height, 560), a.height);
    return { ...defaults, width, height, x: Math.min(saved.x, a.x + a.width - width), y: Math.min(saved.y, a.y + a.height - height) };
  } catch { return defaults; }
}
function createWindow() {
  window = new BrowserWindow({
    ...windowOptions(), title: 'TEA VPN', backgroundColor: '#0A111B', show: false,
    autoHideMenuBar: process.platform !== 'darwin',
    icon: path.join(__dirname, '../dist/icon.png'),
    webPreferences: { preload: path.join(__dirname, 'preload.cjs'), contextIsolation: true, nodeIntegration: false, sandbox: true, webSecurity: true, spellcheck: false },
  });
  window.webContents.setWindowOpenHandler(() => ({ action: 'deny' }));
  window.webContents.on('will-navigate', event => event.preventDefault());
  window.webContents.on('will-attach-webview', event => event.preventDefault());
  window.once('ready-to-show', () => window?.show());
  window.on('close', () => {
    try {
      fs.mkdirSync(app.getPath('userData'), { recursive: true });
      fs.writeFileSync(path.join(app.getPath('userData'), 'window.json'), JSON.stringify(window.getNormalBounds()));
    } catch { /* Window position must not prevent exiting. */ }
  });
  window.on('closed', () => { window = undefined; });
  window.loadURL(APP_URL);
}
function assertSender(event) {
  if (!window || event.sender !== window.webContents || event.senderFrame !== event.sender.mainFrame || !isAppURL(event.senderFrame.url)) throw new Error('Untrusted sender');
}
if (!app.requestSingleInstanceLock()) app.quit();
else {
  app.on('second-instance', () => { if (!window) createWindow(); else { if (window.isMinimized()) window.restore(); window.show(); window.focus(); } });
  app.whenReady().then(() => {
    const root = path.resolve(__dirname, '../dist');
    protocol.handle('tea', async request => {
      const filename = resolveResource(root, request.url);
      if (request.method !== 'GET' || !filename) return new Response('Not found', { status: 404 });
      try {
        const result = await net.fetch(pathToFileURL(filename).href);
        const headers = new Headers(result.headers);
        headers.set('Content-Security-Policy', csp);
        headers.set('X-Content-Type-Options', 'nosniff');
        return new Response(result.body, { status: result.status, headers });
      } catch { return new Response('Not found', { status: 404 }); }
    });
    session.defaultSession.setPermissionRequestHandler((_contents, _permission, callback) => callback(false));
    session.defaultSession.setPermissionCheckHandler(() => false);
    session.defaultSession.webRequest.onBeforeRequest({ urls: ['http://*/*', 'https://*/*', 'ws://*/*', 'wss://*/*'] }, (_details, callback) => callback({ cancel: true }));
    ipcMain.handle('tea:info', event => { assertSender(event); return { version: app.getVersion(), platform: process.platform, arch: process.arch, isPackaged: app.isPackaged }; });
    ipcMain.handle('tea:open-external', async (event, key) => {
      assertSender(event);
      const url = externalURL(key, config);
      if (!url) return { ok: false, message: 'not-configured' };
      try { await shell.openExternal(url); return { ok: true }; }
      catch { return { ok: false, message: 'open-failed' }; }
    });
    const menu = [
      ...(process.platform === 'darwin' ? [{ role: 'appMenu' }] : []),
      { role: 'editMenu' },
      { label: 'View', submenu: [{ role: 'resetZoom' }, { role: 'zoomIn' }, { role: 'zoomOut' }, { type: 'separator' }, { role: 'togglefullscreen' }, ...(!app.isPackaged ? [{ role: 'toggleDevTools' }] : [])] },
      { role: 'windowMenu' },
      ...(process.platform === 'darwin' ? [] : [{ label: 'File', submenu: [{ role: 'quit' }] }]),
    ];
    Menu.setApplicationMenu(Menu.buildFromTemplate(menu));
    createWindow();
    app.on('activate', () => { if (!window) createWindow(); });
  }).catch(error => { console.error('TEA VPN startup failed:', error.message); app.exit(1); });
  app.on('window-all-closed', () => { if (process.platform !== 'darwin') app.quit(); });
}
