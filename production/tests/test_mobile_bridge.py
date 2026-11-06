"""Exercise the delayed Telegram SDK handoff without browser/network access."""
import json
import shutil
import subprocess
from pathlib import Path

import pytest


@pytest.mark.parametrize("position", ["query", "fragment"])
def test_signed_data_is_captured_after_sdk_load_and_explicit_consent(position):
    node = shutil.which("node")
    if not node:
        pytest.skip("Node is required for the standalone browser bridge test")
    source = (Path(__file__).parents[1] / "web/mobile-auth-bridge.js").read_text()
    script = r'''
const vm = require('node:vm');
const assert = require('node:assert/strict');
const requestID = 'mra_' + 'a'.repeat(24);
const startParam = 'mobile_' + requestID;
const elements = [];
class Element {
  constructor(tag) { this.tag = tag; this.style = {}; this.children = []; elements.push(this); }
  append(...items) { this.children.push(...items); }
  remove() { this.removed = true; }
}
const document = {
  body: new Element('body'), head: new Element('head'),
  createElement: tag => new Element(tag),
  getElementById: id => elements.find(e => e.id === id) || null,
};
const calls = [], timers = [];
const location = {protocol:'https:', hostname:'vpntea.store', search:'', hash:''};
if (POSITION === 'query') location.search = '?tgWebAppStartParam=' + startParam;
else location.hash = '#tgWebAppStartParam=' + startParam;
const context = {document, location, window:{}, URLSearchParams,
  setTimeout: callback => timers.push(callback),
  fetch: async (url, options) => {
    calls.push({url, options});
    return {ok:true, json:async () => ({user_code:'ABCD-1234',device_name:'Synthetic Android'})};
  },
};
vm.runInNewContext(SOURCE, context);
assert.equal(document.body.children.length, 0, 'must wait for SDK before capturing app');
assert.equal(calls.length, 0, 'no browser auth side effect before signed context');
const sdk = document.head.children.find(e => e.tag === 'script');
assert.equal(sdk.src, 'https://telegram.org/js/telegram-web-app.js?64');
context.window.Telegram = {WebApp: {initData:'synthetic-signed-init-data',initDataUnsafe:{start_param:startParam},ready(){}}};
sdk.onload();
(async () => {
  await new Promise(resolve => setImmediate(resolve));
  assert.equal(calls.length, 1);
  const button = elements.find(e => e.textContent === 'Подтвердить вход');
  assert.equal(button.disabled, false);
  assert.equal(calls[0].url, '/api/mobile/v1/auth/telegram/request/' + requestID);
  await button.onclick();
  assert.equal(calls.length, 2);
  const body = JSON.parse(calls[1].options.body);
  assert.deepEqual(body, {request_id:requestID,init_data:'synthetic-signed-init-data',user_code:'ABCD-1234',consent:true});
  assert.equal(calls[1].options.credentials, 'omit');
  assert.equal(calls[1].options.redirect, 'error');
  assert(!JSON.stringify(calls.map(c => c.url)).includes('synthetic-signed-init-data'));
})().catch(error => { console.error(error); process.exitCode = 1; });
'''
    result = subprocess.run([node, "-e", "const POSITION=" + json.dumps(position) + "; const SOURCE=" + json.dumps(source) + ";" + script],
                            capture_output=True, text=True, timeout=10)
    assert result.returncode == 0, result.stderr
