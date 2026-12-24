const {test} = require('node:test');
const assert = require('node:assert/strict');
const {readFileSync} = require('node:fs');
const {join} = require('node:path');
const {JSDOM} = require('jsdom');

test('the Admin card reports the Event basics switches and offers no separate control', async t => {
  const dom = new JSDOM('<section id="settings"></section>', {runScripts:'outside-only',pretendToBeVisual:true});
  const w = dom.window; t.after(() => w.close());
  w.eval(readFileSync(join(__dirname,'../static/engagement-settings.js'),'utf8'));
  const root = w.document.querySelector('#settings');
  await w.EngagementSettings.mount(root, async () => ({modules:{quiz:false, engagement:true}, quiz_enabled:false, managed_by:'event_basics'}));
  assert.match(root.textContent, /Quizzes are off/);
  assert.match(root.textContent, /Polls, surveys, session ratings and audience questions are on/);
  assert.match(root.textContent, /Event basics/);
  assert.equal(root.querySelectorAll('button').length, 0);
});
