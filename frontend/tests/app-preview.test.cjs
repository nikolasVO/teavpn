const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const Module = require('node:module');
const { test } = require('node:test');
const { JSDOM } = require('jsdom');
const ts = require('typescript');
const React = require('react');

// Exercise the production components without building the complete application.
// Only Header's unrelated authentication and logo dependencies are substituted.
function loadComponent(relativePath, substitutes = {}) {
  const filename = path.join(__dirname, '../src', relativePath);
  const compiled = ts.transpileModule(fs.readFileSync(filename, 'utf8'), {
    compilerOptions: {
      jsx: ts.JsxEmit.ReactJSX,
      module: ts.ModuleKind.CommonJS,
      target: ts.ScriptTarget.ES2020,
    },
  }).outputText;
  const loaded = new Module(filename, module);
  loaded.filename = filename;
  loaded.paths = module.paths;
  const localRequire = Module.createRequire(filename);
  loaded.require = name => Object.hasOwn(substitutes, name) ? substitutes[name] : localRequire(name);
  loaded._compile(compiled, filename);
  return loaded.exports;
}

const { AppTerminalPreview } = loadComponent('components/home/AppTerminalPreview.tsx');
const { Header } = loadComponent('components/layout/Header.tsx', {
  '@/components/common/Logo': { Logo: () => React.createElement('span', null, 'VPN TEA') },
  '@/contexts/AuthContext': { useAuth: () => ({ session: null }) },
});

function mount(t, element, { reducedMotion = false } = {}) {
  const dom = new JSDOM('<main id="root"></main>', { url: 'https://preview.test/' });
  const networkRequests = [];
  const forbidNetwork = () => {
    networkRequests.push('request');
    throw new Error('The local interface preview must not make network requests');
  };
  const savedGlobals = new Map();
  for (const [name, value] of Object.entries({
    window: dom.window,
    document: dom.window.document,
    navigator: dom.window.navigator,
    IS_REACT_ACT_ENVIRONMENT: true,
    fetch: forbidNetwork,
    XMLHttpRequest: forbidNetwork,
  })) {
    savedGlobals.set(name, Object.getOwnPropertyDescriptor(globalThis, name));
    Object.defineProperty(globalThis, name, { value, configurable: true, writable: true });
  }
  dom.window.fetch = forbidNetwork;
  dom.window.XMLHttpRequest = forbidNetwork;

  const mediaQueries = new Map();
  dom.window.matchMedia = query => {
    if (!mediaQueries.has(query)) {
      const listeners = new Set();
      mediaQueries.set(query, {
        matches: query.includes('reduced-motion') ? reducedMotion : true,
        listeners,
        addEventListener: (_, callback) => listeners.add(callback),
        removeEventListener: (_, callback) => listeners.delete(callback),
      });
    }
    return mediaQueries.get(query);
  };

  // A deterministic clock checks transitions and cancellation without wall-clock
  // sleeps; each callback commits React effects before advancing to the next.
  let now = 0;
  let timerId = 0;
  const timers = new Map();
  dom.window.setTimeout = (callback, delay) => {
    const id = ++timerId;
    timers.set(id, { at: now + delay, callback });
    return id;
  };
  dom.window.clearTimeout = id => timers.delete(id);
  const { createRoot } = require('react-dom/client');
  const root = createRoot(dom.window.document.getElementById('root'));
  let mounted = true;
  const unmount = () => {
    if (mounted) React.act(() => root.unmount());
    mounted = false;
  };
  t.after(() => {
    unmount();
    dom.window.close();
    for (const [name, descriptor] of savedGlobals) {
      if (descriptor) Object.defineProperty(globalThis, name, descriptor);
      else delete globalThis[name];
    }
  });
  React.act(() => root.render(element));

  return {
    document: dom.window.document,
    window: dom.window,
    networkRequests,
    timers,
    mediaQueries,
    unmount,
    find: selector => dom.window.document.querySelector(selector),
    click: element => React.act(() => element.click()),
    change: (element, value) => React.act(() => {
      element.value = value;
      element.dispatchEvent(new dom.window.Event('change', { bubbles: true }));
    }),
    setMedia: (query, matches) => React.act(() => {
      const media = dom.window.matchMedia(query);
      media.matches = matches;
      for (const callback of media.listeners) callback();
    }),
    advance: duration => {
      const target = now + duration;
      let next;
      while ((next = [...timers].sort((a, b) => a[1].at - b[1].at).find(([, timer]) => timer.at <= target))) {
        const [id, timer] = next;
        now = timer.at;
        timers.delete(id);
        React.act(() => timer.callback());
      }
      now = target;
    },
  };
}

const power = ui => ui.find('[data-testid="app-preview-connect"]');
const status = ui => ui.find('.terminal-phone-status').textContent;

test('app preview connects and disconnects locally, with visible pending states and repeat-click protection', t => {
  const ui = mount(t, React.createElement(AppTerminalPreview));
  assert.match(status(ui), /Отключено/);
  assert.equal(power(ui).getAttribute('aria-pressed'), 'false');
  assert.match(ui.find('#app-preview-disclaimer').textContent, /не управляет VPN/);

  ui.click(power(ui));
  assert.match(status(ui), /Подключение\.\.\./);
  assert.equal(power(ui).disabled, true);
  assert.equal(power(ui).getAttribute('aria-busy'), 'true');
  ui.click(power(ui));
  assert.equal(ui.timers.size, 1);
  ui.advance(250);
  assert.match(status(ui), /Подключение\.\.\./);
  ui.advance(1500);
  assert.match(status(ui), /Подключено/);
  assert.equal(power(ui).disabled, false);
  assert.equal(power(ui).getAttribute('aria-pressed'), 'true');

  ui.click(power(ui));
  assert.match(status(ui), /Отключение\.\.\./);
  assert.equal(power(ui).disabled, true);
  ui.advance(1500);
  assert.match(status(ui), /Отключено/);
  assert.equal(power(ui).getAttribute('aria-pressed'), 'false');
  assert.equal(ui.timers.size, 0);
  assert.equal(ui.networkRequests.length, 0);
});

test('country selection and settings stay interactive without opening a connection', t => {
  const ui = mount(t, React.createElement(AppTerminalPreview));
  const select = ui.find('#preview-country');
  assert.deepEqual([...select.options].map(option => option.textContent), ['Нидерланды', 'Германия']);
  ui.change(select, 'Германия');
  const settings = ui.find('button[aria-label="Настройки макета"]');
  ui.click(settings);
  assert.equal(settings.getAttribute('aria-pressed'), 'true');
  assert.match(ui.find('#app-preview-settings').textContent, /Страна: Германия/);
  assert.match(ui.find('#app-preview-settings').textContent, /VPN на этом сайте не включается/);
  assert.match(status(ui), /Отключено/);
  ui.click(settings);
  assert.equal(ui.find('#app-preview-settings'), null);
  assert.equal(ui.timers.size, 0);
  assert.equal(ui.networkRequests.length, 0);
});

test('enabling reduced motion shortens an active transition and cancels its old timer', t => {
  const ui = mount(t, React.createElement(AppTerminalPreview));
  ui.click(power(ui));
  ui.advance(250);
  assert.match(status(ui), /Подключение\.\.\./);
  ui.setMedia('(prefers-reduced-motion: reduce)', true);
  assert.equal(ui.find('[data-testid="app-preview"]').dataset.reducedMotion, 'true');
  assert.equal(ui.timers.size, 1);
  ui.advance(250);
  assert.match(status(ui), /Подключено/);
  assert.equal(ui.timers.size, 0);
  ui.click(power(ui));
  ui.advance(250);
  assert.match(status(ui), /Отключено/);
});

for (const pendingState of ['connecting', 'disconnecting']) {
  test(`leaving the app preview while ${pendingState} removes timers and preference listeners`, t => {
    const ui = mount(t, React.createElement(AppTerminalPreview));
    ui.click(power(ui));
    if (pendingState === 'disconnecting') {
      ui.advance(1500);
      ui.click(power(ui));
    }
    assert.equal(ui.timers.size, 1);
    ui.unmount();
    assert.equal(ui.timers.size, 0);
    for (const media of ui.mediaQueries.values()) assert.equal(media.listeners.size, 0);
    ui.advance(5000);
    assert.equal(ui.document.getElementById('root').childElementCount, 0);
    assert.equal(ui.networkRequests.length, 0);
  });
}

test('mobile menu closes on the current route, Escape returns focus, and desktop resize closes it', t => {
  const { MemoryRouter } = require('react-router-dom');
  const ui = mount(t, React.createElement(MemoryRouter, null, React.createElement(Header)));
  const trigger = ui.find('[data-testid="mobile-menu-button"]');
  const menu = () => ui.find('[data-testid="mobile-menu"]');
  ui.click(trigger);
  assert.equal(trigger.getAttribute('aria-expanded'), 'true');
  ui.click(ui.find('[data-testid="mobile-nav-home"]'));
  assert.equal(menu(), null);

  ui.click(trigger);
  ui.find('[data-testid="mobile-nav-tariffs"]').focus();
  React.act(() => ui.window.dispatchEvent(new ui.window.KeyboardEvent('keydown', { key: 'Escape', cancelable: true })));
  assert.equal(menu(), null);
  assert.equal(ui.document.activeElement, trigger);
  assert.equal(trigger.getAttribute('aria-expanded'), 'false');

  ui.click(trigger);
  ui.setMedia('(max-width: 1020px)', false);
  assert.equal(menu(), null);
  ui.setMedia('(max-width: 1020px)', true);
  assert.equal(menu(), null);
  ui.click(trigger);
  ui.click(ui.find('[data-testid="mobile-nav-tariffs"]'));
  assert.equal(menu(), null);
  assert.equal(ui.find('[data-testid="nav-tariffs"]').getAttribute('aria-current'), 'page');
  assert.equal(ui.find('[data-testid="header-login-link"]').getAttribute('href'), '/login');
  ui.unmount();
  for (const media of ui.mediaQueries.values()) assert.equal(media.listeners.size, 0);
});
