import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createRequire } from 'node:module';
const { externalURL, resolveResource, isAppURL, httpsURL } = createRequire(import.meta.url)('../electron/security.cjs');
test('local protocol cannot read outside the packaged renderer', () => {
  assert.equal(resolveResource('/app/dist', 'tea://app/assets/home.svg'), '/app/dist/assets/home.svg');
  for (const url of ['tea://other/index.html', 'file:///etc/passwd', 'tea://app/..%2f../secret', 'tea://app/%5c..%5csecret', 'tea://app/%00', 'tea://app/%E0%A4%A']) assert.equal(resolveResource('/app/dist', url), null, url);
});
test('IPC accepts only app document, not a child frame or arbitrary URL', () => {
  assert.ok(isAppURL('tea://app/index.html'));
  for (const url of ['https://app/index.html', 'tea://evil/index.html', 'tea://app/assets/home.svg', 'tea://app/index.html?other']) assert.equal(isAppURL(url), false);
});
test('external actions only use configured https destinations', () => {
  const config = {website_url:'https://example.com', support_username:'@TeaSupportExample', privacy_url:'', terms_url:'javascript:alert(1)'};
  assert.equal(externalURL('website', config), 'https://example.com/');
  assert.equal(externalURL('support', config), 'https://t.me/TeaSupportExample');
  for (const key of ['privacy', 'terms', 'https://arbitrary.com', '__proto__', null]) assert.equal(externalURL(key, config), null);
  for (const value of ['file:///etc/passwd','https://user:pass@example.com','https://example.com:0','https://example.com:65536','https://example.com\n']) assert.equal(httpsURL(value), null);
  assert.equal(httpsURL('HTTPS://example.com:443'), 'https://example.com/');
});
