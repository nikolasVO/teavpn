const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { test } = require('node:test');
const ts = require('typescript');

function loadConfig(file) {
  const source = fs.readFileSync(path.join(__dirname, '../src/config', file), 'utf8');
  const output = ts.transpileModule(source, {
    compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2020 },
  }).outputText;
  const compiled = { exports: {} };
  new Function('module', 'exports', 'require', output)(compiled, compiled.exports, require);
  return compiled.exports;
}

const { getSubscriptionOffer, formatCatalogMoney } = loadConfig('subscriptionPresentation.ts');
const { EMPTY_ROUTER_DELIVERY, getRouterProduct, validateRouterDelivery } = loadConfig('routerCatalog.ts');

const tariff = (overrides = {}) => ({
  id: 'real-max-1', category: 'standard', name: 'Legacy plan', periodMonths: 1,
  price: 2990, currency: 'KZT', devicesLimit: 5, description: '', features: [], ...overrides,
});
const realCatalog = [
  tariff(),
  tariff({ id: 'real-max-3', periodMonths: 3, price: 7490 }),
  tariff({ id: 'real-max-12', periodMonths: 12, price: 24990 }),
];

test('each supported duration preserves the backend identifier, total and currency', () => {
  for (const [period, id, total] of [[1, 'real-max-1', 2990], [3, 'real-max-3', 7490], [12, 'real-max-12', 24990]]) {
    const offer = getSubscriptionOffer(realCatalog, 'standard', period);
    assert.equal(offer.tariff.id, id);
    assert.equal(offer.tariff.price, total);
    assert.equal(offer.currency, 'KZT');
    assert.equal(offer.monthlyPrice, total / period);
  }
});

test('missing six-month and ULTRA offers stay unavailable without selecting another offer', () => {
  for (const [category, period] of [['standard', 6], ['vip', 1], ['vip', 3], ['vip', 6], ['vip', 12]]) {
    const offer = getSubscriptionOffer(realCatalog, category, period);
    assert.equal(offer.tariff, undefined);
    assert.equal(offer.monthlyPrice, null);
    assert.equal(offer.saving, 0);
  }
});

test('savings compare the same currency and device allowance against monthly payment', () => {
  assert.equal(getSubscriptionOffer(realCatalog, 'standard', 3).saving, 1480);
  assert.equal(getSubscriptionOffer(realCatalog, 'standard', 12).saving, 10890);
  for (const overrides of [{ currency: 'RUB' }, { devicesLimit: 10 }, { priceIsFrom: true }]) {
    assert.equal(getSubscriptionOffer([realCatalog[0], tariff({ periodMonths: 3, price: 7490, ...overrides })], 'standard', 3).saving, 0);
  }
});

test('unavailable or malformed prices cannot produce a purchasable offer', () => {
  for (const overrides of [{ available: false }, { price: -1 }, { price: NaN }, { price: Infinity }, { periodMonths: 1.5 }]) {
    assert.equal(getSubscriptionOffer([tariff(overrides)], 'standard', 1).tariff, undefined);
  }
  assert.equal(getSubscriptionOffer([tariff({ price: 0 })], 'standard', 1).tariff.price, 0);
});

test('money formatting uses the tariff currency rather than a fixed ruble suffix', () => {
  assert.match(formatCatalogMoney(7490, 'KZT'), /₸|KZT/);
  assert.doesNotMatch(formatCatalogMoney(7490, 'KZT'), /₽|RUB/);
});

const delivery = {
  ...EMPTY_ROUTER_DELIVERY,
  recipient: 'Иван Иванов', email: 'owner@example.com', country: 'Казахстан',
  city: 'Алматы', address: 'Примерная улица, 10',
};
const product = getRouterProduct('ultra');

test('a complete delivery draft validates without requiring optional contact fields', () => {
  assert.deepEqual(validateRouterDelivery(delivery, product), {});
});

test('an empty delivery draft identifies all required fields', () => {
  assert.deepEqual(Object.keys(validateRouterDelivery(EMPTY_ROUTER_DELIVERY, product)).sort(), ['address', 'city', 'country', 'email', 'recipient']);
});

test('invalid email, phone punctuation and excessive notes are rejected', () => {
  const errors = validateRouterDelivery({ ...delivery, email: 'owner@', phone: '-------', note: 'x'.repeat(501) }, product);
  assert.deepEqual(Object.keys(errors).sort(), ['email', 'note', 'phone']);
  assert.deepEqual(validateRouterDelivery({ ...delivery, phone: '+7 (701) 234-56-78', postalCode: '050000' }, product), {});
});

test('delivery cannot choose an unknown or unconfirmed bundle', () => {
  const configured = { ...product, bundles: [
    { id: 'confirmed', confirmed: true, title: 'Confirmed kit', price: 1, description: '' },
    { id: 'draft', confirmed: false, title: 'Draft kit', price: 1, description: '' },
  ] };
  assert.deepEqual(validateRouterDelivery({ ...delivery, bundleId: 'confirmed' }, configured), {});
  for (const bundleId of ['draft', 'unknown']) {
    assert.equal(typeof validateRouterDelivery({ ...delivery, bundleId }, configured).bundleId, 'string');
  }
});
