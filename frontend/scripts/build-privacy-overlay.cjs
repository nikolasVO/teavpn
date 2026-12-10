/* Prepare only the privacy document in an existing public bundle.
 * No production access, no rebuild of commercial pages, no deployment.
 */
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const crypto = require('node:crypto');
const parser = require('@babel/parser');
const ts = require('typescript');
const src = path.resolve(__dirname, '../src');
const hash = data => crypto.createHash('sha256').update(data).digest('hex');

function publicModule(file) {
  const resolved = fs.realpathSync(file);
  if (!resolved.startsWith(src + path.sep)) throw new Error('Public source root required');
  if (resolved.endsWith('.json')) return JSON.parse(fs.readFileSync(resolved, 'utf8'));
  const module = {exports: {}};
  const code = ts.transpileModule(fs.readFileSync(resolved, 'utf8'), {
    compilerOptions: {module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2020, esModuleInterop: true}
  }).outputText;
  const localRequire = name => {
    let dest = name.startsWith('@/') ? path.join(src, name.slice(2)) : path.resolve(path.dirname(resolved), name);
    if (!fs.existsSync(dest)) dest += '.ts';
    return publicModule(dest);
  };
  const wrapper = new vm.Script('(function(require,module,exports,process){' + code + '\n})');
  wrapper.runInNewContext({})(localRequire, module, module.exports,
    {env: {REACT_APP_SITE_URL: 'https://teavpn.cc'}});
  return module.exports;
}

function privacyObjects(text) {
  const found = [];
  function walk(node) {
    if (!node || typeof node !== 'object') return;
    if (node.type === 'ObjectExpression') {
      const values = Object.fromEntries(node.properties.filter(p => p.type === 'ObjectProperty')
        .map(p => [p.key.name || p.key.value, p.value.value]));
      if (values.id === 'privacy' && values.title === 'Политика конфиденциальности') found.push(node);
    }
    for (const [key, value] of Object.entries(node)) {
      if (key === 'loc' || key === 'tokens' || key === 'comments') continue;
      if (Array.isArray(value)) value.forEach(walk);
      else if (value && typeof value === 'object') walk(value);
    }
  }
  walk(parser.parse(text, {sourceType: 'unambiguous'}));
  return found;
}

function build(baseline, output) {
  if (fs.existsSync(output)) throw new Error('Use a new empty output directory');
  const index = fs.readFileSync(path.join(baseline, 'index.html'), 'utf8');
  if (/\bintegrity\s*=/.test(index)) throw new Error('SRI requires separate reviewed replacement');
  const scripts = [...index.matchAll(/src="(\/[^"]+\.js)"/g)].map(m => m[1]);
  const candidates = [];
  for (const url of scripts) {
    const file = path.resolve(baseline, '.' + url);
    if (!file.startsWith(path.resolve(baseline) + path.sep)) throw new Error('Unsafe public script URL');
    const raw = fs.readFileSync(file);
    const text = raw.toString('utf8');
    if (!Buffer.from(text).equals(raw)) throw new Error('Non-UTF8 public bundle');
    for (const node of privacyObjects(text)) candidates.push({url, raw, text, node});
  }
  if (candidates.length !== 1) throw new Error('Expected exactly one existing privacy document');
  const {url, raw, text, node} = candidates[0];
  const policy = publicModule(path.join(src, 'content/legal.ts')).LEGAL_DOCS.privacy;
  const replacement = JSON.stringify(policy);
  const next = text.slice(0, node.start) + replacement + text.slice(node.end);
  const checked = privacyObjects(next);
  if (checked.length !== 1 || checked[0].start !== node.start || checked[0].end !== node.start + replacement.length) {
    throw new Error('Policy replacement changed the bundle structure');
  }
  // Everything outside the one document expression remains byte-for-byte identical.
  if (next.slice(0, node.start) !== text.slice(0, node.start) ||
      next.slice(node.start + replacement.length) !== text.slice(node.end)) {
    throw new Error('Unrelated public code changed');
  }
  const relative = path.posix.join(path.posix.dirname(url), 'main.privacy-' + hash(next).slice(0, 16) + '.js');
  const newIndex = index.split(url).join(relative);
  fs.mkdirSync(path.join(output, path.posix.dirname(relative)), {recursive: true});
  fs.writeFileSync(path.join(output, relative), next);
  fs.writeFileSync(path.join(output, 'index.html'), newIndex);
  const receipt = {old_script: url, new_script: relative, old_sha256: hash(raw), new_sha256: hash(next),
    index_before: hash(index), index_after: hash(newIndex),
    changed_expression: 'LEGAL_DOCS.privacy', unrelated_bundle_bytes_preserved: true,
    commercial_terms_changed: false, deployed: false};
  fs.writeFileSync(output + '-receipt.json', JSON.stringify(receipt, null, 2) + '\n');
  fs.writeFileSync(output + '-policy.json', JSON.stringify(policy, null, 2) + '\n');
  console.log(JSON.stringify(receipt, null, 2));
}

if (require.main === module) {
  const [baseline, output] = process.argv.slice(2);
  if (!baseline || !output) throw new Error('Usage: node build-privacy-overlay.cjs BASELINE_WEB NEW_OUTPUT');
  build(path.resolve(baseline), path.resolve(output));
}
module.exports = {build, privacyObjects};
