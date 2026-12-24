// The Screen design page: edits become a draft, only Publish reaches the room.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const {JSDOM} = require('jsdom');
const root = path.join(__dirname, '..');
const read = file => fs.readFileSync(path.join(root, 'static', file), 'utf8');
const look = {background: '#05070d', accent: '#3d9bff', accent2: '#34d6a4', backdrop: 'aurora', font: 'system', corners: 'soft', graphics: 'illustrated', arrangement: 'split'};
const midnight = {template: 'midnight', ...look, motion: true, logo_size: 'medium', show: {clock: true, progress: true, next: true}, sections: {}};
const agenda = [{id: 'a'.repeat(32), time: '09:00', title: 'Welcome', scene: 'info'}, {id: 'b'.repeat(32), time: '10:00', title: '<b>Coffee</b> break', scene: 'info'}];
const wait = ms => new Promise(resolve => setTimeout(resolve, ms));

(async () => {
  const dom = new JSDOM('<main id="main"></main>', {url: 'https://example.test/desk', runScripts: 'dangerously', pretendToBeVisual: true});
  const {window} = dom, {document} = window;
  window.eval('var EM = {esc: s => String(s).replace(/[&<>"]/g, c => "&#" + c.charCodeAt(0) + ";")};');
  window.eval(read('live-theme.js')); window.eval(read('screen-design.js'));
  const posts = [];
  let conflict = false;
  let state = {revision: 3, event: 'Example', published: midnight, draft: null, draft_note: '', can_restore: false, logo: null, ai: false, agenda,
    templates: [{id: 'midnight', label: 'Midnight', description: '', ...look}, {id: 'gala', label: 'Gala', description: '', ...look, accent: '#e9bf6b', font: 'serif'}, {id: 'ivory', label: 'Ivory', description: '', ...look, background: '#faf6ec', arrangement: 'centered'}],
    options: {arrangement: ['split', 'centered'], backdrop: ['plain', 'aurora'], font: ['system', 'serif'], corners: ['soft'], graphics: ['illustrated'], logo_size: ['medium'], layout: ['auto', 'hero'], icon: ['auto', 'coffee', 'music']}};
  const options = {url: () => 'https://example.test/live', get: async () => structuredClone(state), post: async (url, body) => {
    posts.push(structuredClone({url, body}));
    if (conflict) throw Object.assign(new Error('changed'), {status: 409});
    state = {...state, revision: state.revision + 1, ...(body.action === 'publish' ? {published: body.design, draft: null} : {draft: body.design})};
    return structuredClone(state);
  }};
  await window.eval('EM.screenDesign').mount(document.getElementById('main'), options);
  const $ = selector => document.querySelector(selector);
  assert($('#design-publish').disabled, 'nothing to publish yet');
  assert(!$('#design-strip b'), 'agenda titles are text, not markup');
  assert.match($('#design-ai-status').textContent, /AI is not connected/);
  assert(new URL($('#design-frame').src).searchParams.get('studio') === '1');

  assert.deepEqual([...document.querySelectorAll('.design-templates')].map(group => [...group.querySelectorAll('[data-template]')].map(card => card.dataset.template)),
    [['ivory'], ['midnight', 'gala']], 'light and dark templates are grouped');
  $('#design-prompt').value = 'A light, formal awards dinner';
  $('#design-ask').click();
  await wait(20);
  assert.match($('#design-note').textContent, /Started from Ivory/, 'asking for a light look picks a light template');

  $('#design-prompt').value = 'Formal awards dinner in teal';
  $('#design-ask').click();
  await wait(20);
  assert.match($('#design-note').textContent, /Started from Gala with the colours you named/);
  $('#design-strip [data-index="1"]').click();
  $('[data-icon="music"]').click();
  assert.match($('#design-note').textContent, /Gala/, 'the note stays while the proposal is adjusted');
  await wait(1000);
  assert.equal(posts.length, 1, 'quick edits are saved once');
  assert.deepEqual([posts[0].body.action, posts[0].body.revision, posts[0].body.by, posts[0].body.design.template, posts[0].body.design.accent], ['save', 3, 'designer', 'gala', '#2ed3c6']);
  assert.deepEqual(posts[0].body.design.sections[agenda[1].id], {icon: 'music', layout: 'auto'});
  assert.match($('#design-status').textContent, /Draft saved/);

  $('#design-publish').click();
  await wait(20);
  assert.equal(posts[1].body.action, 'publish');
  assert.match($('#design-status').textContent, /Published/);
  assert($('#design-publish').disabled);

  conflict = true;
  $('[data-template="midnight"]').click();
  assert($('#design-note').hidden, 'a template replaces the proposal and its note');
  await wait(1000);
  assert.match($('#design-status').textContent, /Someone else changed the design/);
  assert(!$('#design-reload').hidden);

  window.eval('EM.screenDesign.unmount()');
  dom.window.close();
  console.log('Screen design drafts, publishes and reports conflicts.');
})().catch(error => { console.error(error); process.exitCode = 1; });
