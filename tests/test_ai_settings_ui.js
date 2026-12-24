const {test} = require('node:test');
const assert = require('node:assert/strict');
const {readFileSync} = require('node:fs');
const {join} = require('node:path');
const {JSDOM} = require('jsdom');

const FEATURES = [{id: 'feedback', label: 'Judge feedback', on: true, fixed: false}, {id: 'design', label: 'Designer', on: false, fixed: true}];
const base = {managed_by: 'admin', connected: false, problem: '', revision: 0, base_url: '', model: '', has_key: false, features: FEATURES};
const settle = () => new Promise(resolve => setTimeout(resolve, 0));

async function page(t, data, reply) {
  const dom = new JSDOM('<main id="root"></main>', {runScripts: 'outside-only', pretendToBeVisual: true});
  const w = dom.window; t.after(() => w.close());
  w.EM = {esc: value => String(value).replace(/[&<>"']/g, c => '&#' + c.charCodeAt(0) + ';')};
  w.confirm = () => true;
  w.eval(readFileSync(join(__dirname, '../static/ai-settings.js'), 'utf8'));
  const root = w.document.querySelector('#root'), sent = [];
  let saved = 0;
  await w.EM.aiSettings.mount(root, {get: async () => data, post: async (path, body) => { sent.push(body); return reply(body); }, onSaved: () => saved++});
  return {w, root, sent, $: selector => root.querySelector(selector), saved: () => saved};
}

test('a shortcut, Find models and Save and test set the connection up', async t => {
  const p = await page(t, base, body => body.action === 'test' ? {ok: true, models: ['a<b'], message: body.model ? 'a<b answered in 1 seconds.' : '1 models found. Choose one.'}
    : {...base, connected: true, revision: 1, base_url: body.base_url, model: body.model, has_key: true});
  p.$('[data-url*="11434"]').click();
  assert.equal(p.$('[name=base_url]').value, 'http://localhost:11434/v1');
  assert.ok(p.w.EM.aiSettings.dirty);
  p.$('#ai-test').click(); await settle();
  assert.equal(p.$('[name=model]').value, 'a<b');
  p.$('[name=api_key]').value = 'synthetic';
  p.$('#ai-form').dispatchEvent(new p.w.Event('submit', {cancelable: true})); await settle(); await settle();
  assert.deepEqual(p.sent.map(body => body.action), ['test', 'save', 'test']);
  assert.deepEqual({...p.sent[1].features}, {feedback: true});
  assert.equal(p.sent[2].api_key, undefined);
  assert.equal(p.$('[name=api_key]').value, '');
  assert.match(p.$('#ai-status').textContent, /Saved\. a<b answered/);
  assert.equal(p.w.EM.aiSettings.dirty, false);
  assert.equal(p.saved(), 1);
});

test('a failed test says the settings were saved but do not work', async t => {
  const p = await page(t, {...base, base_url: 'http://localhost:1/v1', model: 'm'}, body => body.action === 'test' ? {ok: false, models: [], message: 'No answer.'} : {...base, base_url: 'http://localhost:1/v1', model: 'm', revision: 1});
  p.$('#ai-form').dispatchEvent(new p.w.Event('submit', {cancelable: true})); await settle(); await settle();
  assert.match(p.$('#ai-status').textContent, /Saved, but the test failed\. No answer\./);
  assert.ok(p.$('#ai-status').classList.contains('error'));
});

test('a connection from the environment is shown and cannot be edited', async t => {
  const p = await page(t, {...base, managed_by: 'environment', connected: true, base_url: 'https://ai.example/v1', model: 'm', has_key: true}, async () => ({ok: true, models: [], message: 'ok'}));
  assert.equal(p.$('[name=base_url]'), null);
  assert.match(p.root.textContent, /ai\.example.*server environment/s);
  p.$('#ai-test').click(); await settle();
  assert.deepEqual({...p.sent[0]}, {action: 'test'});
  const off = await page(t, {...base, managed_by: 'off'}, () => ({}));
  assert.match(off.root.textContent, /switched off for this server/);
  assert.equal(off.$('form'), null);
});
