'use strict';
const path = require('node:path');
const APP_URL = 'tea://app/index.html';
function isAppURL(value) {
  try { const url = new URL(value); return url.protocol === 'tea:' && url.host === 'app' && url.pathname === '/index.html' && !url.search; }
  catch { return false; }
}
function resolveResource(root, value) {
  try {
    const url = new URL(value);
    if (url.protocol !== 'tea:' || url.host !== 'app') return null;
    const filename = decodeURIComponent(url.pathname === '/' ? '/index.html' : url.pathname);
    if (filename.includes('\0') || filename.includes('\\')) return null;
    const result = path.resolve(root, '.' + filename);
    const relative = path.relative(root, result);
    return relative && !relative.startsWith('..') && !path.isAbsolute(relative) ? result : null;
  } catch { return null; }
}
function httpsURL(value) {
  if (typeof value !== 'string' || /[\s\x00-\x1f\x7f]/u.test(value)) return null;
  try {
    const url = new URL(value);
    if (url.protocol !== 'https:' || !url.hostname || url.username || url.password || url.port === '0') return null;
    return url.href;
  } catch { return null; }
}
function externalURL(key, config) {
  switch (key) {
    case 'website': return httpsURL(config.website_url);
    case 'privacy': return httpsURL(config.privacy_url);
    case 'terms': return httpsURL(config.terms_url);
    case 'support': {
      const username = typeof config.support_username === 'string' ? config.support_username.replace(/^@/, '') : '';
      return /^[A-Za-z][A-Za-z0-9_]{4,31}$/.test(username) ? `https://t.me/${username}` : null;
    }
    default: return null;
  }
}
module.exports = { APP_URL, isAppURL, resolveResource, httpsURL, externalURL };
