const {test} = require('node:test');
const assert = require('node:assert/strict');
const {readFileSync} = require('node:fs');
const {join} = require('node:path');
const {JSDOM} = require('jsdom');

test('a time extension updates the visible timer without discarding a selection', async t => {
  const dom = new JSDOM('<div id="engagement-player"></div>', {runScripts:'outside-only', pretendToBeVisual:true});
  const w = dom.window; t.after(() => w.close());
  w.HTMLDialogElement.prototype.showModal = function () { this.setAttribute('open', ''); };
  w.eval(readFileSync(join(__dirname, '../static/engagement-player.js'), 'utf8'));
  const state = {now:100, answered:false, question:{id:'run',kind:'poll',title:'Poll',
    delivery:{id:'delivery',status:'open',ends_at:115},questions:[{type:'single',prompt:'Question?',options:['A','B']}]}};
  const api = async () => state;
  await w.EngagementPlayer.refresh(api);
  const choice = w.document.querySelectorAll('input[type=radio]')[1]; choice.click();
  assert.match(w.document.querySelector('.engagement-timer').textContent, /15 seconds/);
  state.question.delivery.ends_at = 130;
  await w.EngagementPlayer.refresh(api);
  assert.match(w.document.querySelector('.engagement-timer').textContent, /30 seconds/);
  assert.equal(w.document.querySelectorAll('input[type=radio]')[1], choice);
  assert.equal(choice.checked, true);
});

test('a pause and resume preserve an unsubmitted selection', async t => {
  const dom = new JSDOM('<div id="engagement-player"></div>', {runScripts:'outside-only', pretendToBeVisual:true});
  const w = dom.window; t.after(() => w.close());
  w.HTMLDialogElement.prototype.showModal = function () { this.setAttribute('open', ''); };
  w.eval(readFileSync(join(__dirname, '../static/engagement-player.js'), 'utf8'));
  const state = {now:100, answered:false, question:{id:'run',kind:'poll',title:'Poll',
    delivery:{id:'delivery',status:'open',ends_at:115},questions:[{type:'single',prompt:'Question?',options:['A','B']}]}};
  const api = async () => state;
  await w.EngagementPlayer.refresh(api);
  w.document.querySelectorAll('input[type=radio]')[1].click();
  state.question.delivery.status = 'paused'; state.question.delivery.ends_at = null;
  await w.EngagementPlayer.refresh(api);
  assert.equal(w.document.querySelectorAll('input[type=radio]')[1].checked, true);
  state.question.delivery.status = 'open'; state.question.delivery.ends_at = 120;
  await w.EngagementPlayer.refresh(api);
  assert.equal(w.document.querySelectorAll('input[type=radio]')[1].checked, true);
});

test('live question appears and sends the selected answer once', async t => {
  const dom = new JSDOM('<main><textarea aria-label="Pitch notes">draft</textarea><div id="engagement-player"></div></main>', {runScripts:'outside-only', pretendToBeVisual:true});
  const w = dom.window;
  t.after(() => w.close());
  w.HTMLDialogElement.prototype.showModal = function () { this.setAttribute('open', ''); };
  w.HTMLDialogElement.prototype.close = function () { this.removeAttribute('open'); };
  const calls = [];
  const question = {id:'run', kind:'quiz', title:'Knowledge check', progress:{position:1,total:3}, delivery:{id:'delivery', status:'open', ends_at:115},
    questions:[{id:'q1', type:'single', prompt:'Choose one', options:['First', 'Second']}]};
  let state = {question, answered:false, now:100};
  const api = async (path, options) => {
    assert.equal(path, '/api/engagement/player');
    if (options?.body) { calls.push(options.body); state = {...state, answered:true}; return {receipt:{id:'receipt'}}; }
    return state;
  };
  w.eval(readFileSync(join(__dirname, '../static/engagement-player.js'), 'utf8'));
  await w.EngagementPlayer.refresh(api);
  const root = w.document.querySelector('#engagement-player');
  assert.ok(root.querySelector('dialog[open]'));
  assert.match(root.textContent, /Choose one/);
  assert.match(root.textContent, /Question 1 of 3/);
  root.querySelectorAll('input[type=radio]')[1].click();
  root.querySelector('form').dispatchEvent(new w.Event('submit', {bubbles:true, cancelable:true}));
  await new Promise(resolve => setTimeout(resolve, 0));
  assert.deepEqual(JSON.parse(JSON.stringify(calls)), [{run_id:'run', delivery_id:'delivery', choice:1}]);
  assert.match(root.textContent, /Answer saved/);
  assert.equal(root.querySelectorAll('input[type=radio]')[1].checked, true);
  assert.equal(w.document.querySelector('textarea').value, 'draft');
  w.EngagementPlayer.clear();
  assert.equal(root.textContent, '');
});

test('unavailable feature is silent and cleared requests cannot restore content', async t => {
  const dom = new JSDOM('<div id="engagement-player"></div>', {runScripts:'outside-only', pretendToBeVisual:true});
  const w = dom.window;
  t.after(() => w.close());
  w.eval(readFileSync(join(__dirname, '../static/engagement-player.js'), 'utf8'));
  await w.EngagementPlayer.refresh(async () => { throw Object.assign(new Error('Unavailable'), {status:404}); });
  assert.equal(w.document.querySelector('#engagement-player').textContent, '');
  let finish;
  const pending = w.EngagementPlayer.refresh(() => new Promise(resolve => { finish = resolve; }));
  w.EngagementPlayer.clear();
  finish({question:{title:'Private'}, answered:false});
  await pending;
  assert.equal(w.document.querySelector('#engagement-player').textContent, '');
});

test('a new question does not interrupt an attendee editing notes', async t => {
  const dom = new JSDOM('<textarea>draft</textarea><div id="engagement-player"></div>', {runScripts:'outside-only', pretendToBeVisual:true});
  const w = dom.window;
  t.after(() => w.close());
  w.HTMLDialogElement.prototype.showModal = function () { this.setAttribute('open', ''); };
  w.document.querySelector('textarea').focus();
  w.eval(readFileSync(join(__dirname, '../static/engagement-player.js'), 'utf8'));
  await w.EngagementPlayer.refresh(async () => ({now:100, answered:false, question:{id:'run', kind:'poll', title:'Poll',
    delivery:{id:'delivery', status:'open', ends_at:null}, questions:[{type:'single', prompt:'Question?', options:['A','B']}]}}));
  assert.equal(w.document.querySelector('dialog[open]'), null);
  assert.equal(w.document.activeElement, w.document.querySelector('textarea'));
  const button = w.document.querySelector('.engagement-reopen');
  assert.equal(button.hidden, false);
  button.click();
  assert.ok(w.document.querySelector('dialog[open]'));
});

test('a closed question is not presented as a new live prompt', async t => {
  const dom = new JSDOM('<div id="engagement-player"></div>', {runScripts:'outside-only', pretendToBeVisual:true});
  const w = dom.window; t.after(() => w.close());
  w.HTMLDialogElement.prototype.showModal = function () { this.setAttribute('open', ''); };
  w.eval(readFileSync(join(__dirname, '../static/engagement-player.js'), 'utf8'));
  await w.EngagementPlayer.refresh(async () => ({now:200, answered:false, question:{id:'run',kind:'poll',title:'Past',
    delivery:{id:'delivery',status:'open',ends_at:150},questions:[{type:'single',prompt:'Past question?',options:['A','B']}]}}));
  assert.equal(w.document.querySelector('dialog[open]'), null);
});

test('a scored result is shown separately, and unscored polls do not show zero points', async t => {
  const dom = new JSDOM('<div id="engagement-score"></div><div id="engagement-player"></div>', {runScripts:'outside-only', pretendToBeVisual:true});
  const w = dom.window; t.after(() => w.close());
  w.eval(readFileSync(join(__dirname, '../static/engagement-player.js'), 'utf8'));
  let score = null;
  const api = async () => ({question:null, answered:false, now:100, score});
  await w.EngagementPlayer.refresh(api);
  assert.equal(w.document.querySelector('#engagement-score').hidden, true);
  score = {earned:2, available:3};
  await w.EngagementPlayer.refresh(api);
  assert.match(w.document.querySelector('#engagement-score').textContent, /2 of 3/);
});

test('a paused question is described as paused rather than closed', async t => {
  const dom = new JSDOM('<div id="engagement-player"></div>', {runScripts:'outside-only', pretendToBeVisual:true});
  const w = dom.window; t.after(() => w.close());
  w.eval(readFileSync(join(__dirname, '../static/engagement-player.js'), 'utf8'));
  await w.EngagementPlayer.refresh(async () => ({now:100, answered:false, question:{id:'run',kind:'poll',title:'Poll',
    delivery:{id:'delivery',status:'paused',ends_at:null},questions:[{type:'single',prompt:'Question?',options:['A','B']}]}}));
  assert.match(w.document.querySelector('#engagement-player').textContent, /paused/i);
  assert.ok(w.document.querySelector('#engagement-player button[type=submit]').disabled);
});

test('revealed question explains the answer', async t => {
  const dom = new JSDOM('<div id="engagement-player"></div>', {runScripts:'outside-only', pretendToBeVisual:true});
  const w = dom.window; t.after(() => w.close());
  w.eval(readFileSync(join(__dirname, '../static/engagement-player.js'), 'utf8'));
  await w.EngagementPlayer.refresh(async () => ({now:100, answered:true, selection:0, question:{id:'run',kind:'quiz',title:'Quiz',
    delivery:{id:'delivery',status:'revealed',ends_at:90},questions:[{type:'single',prompt:'Question?',options:['A','B'],correct:[0],explanation:'A is correct because…'}]}}));
  assert.match(w.document.querySelector('#engagement-player').textContent, /A is correct because/);
});

test('an open question stays on screen until its answer is shown, unless the attendee closed it', async t => {
  for (const leave of [false, true]) {
    const dom = new JSDOM('<div id="engagement-player"></div>', {runScripts:'outside-only', pretendToBeVisual:true});
    const w = dom.window; t.after(() => w.close());
    w.HTMLDialogElement.prototype.showModal = function () { this.setAttribute('open', ''); };
    w.HTMLDialogElement.prototype.close = function () { this.removeAttribute('open'); };
    w.eval(readFileSync(join(__dirname, '../static/engagement-player.js'), 'utf8'));
    const show = status => w.EngagementPlayer.refresh(async () => ({now:100, answered:false, question:{id:'run',kind:'quiz',title:'Quiz',
      delivery:{id:'delivery',status,ends_at:status === 'open' ? 110 : 100},questions:[{type:'single',prompt:'Question?',options:['A','B'],...(status === 'revealed' ? {correct:[0]} : {})}]}}));
    await show('open');
    if (leave) [...w.document.querySelectorAll('button')].find(button => button.textContent === 'Return to event').click();
    await show('closed'); await show('revealed');
    assert.equal(!!w.document.querySelector('dialog[open]'), !leave);
    assert.match(w.document.querySelector('dialog').textContent, /Correct answer: A/);
    w.EngagementPlayer.clear();
  }
});

test('an open survey is answered in one go, keeps unsent answers and checks required questions', async t => {
  const dom = new JSDOM('<main><div id="engagement-questions"></div><div id="engagement-player"></div></main>', {runScripts:'outside-only', pretendToBeVisual:true});
  const w = dom.window; t.after(() => w.close());
  w.HTMLDialogElement.prototype.showModal = function () { this.setAttribute('open', ''); };
  w.eval(readFileSync(join(__dirname, '../static/engagement-player.js'), 'utf8'));
  const survey = {id:'run', activity_id:'a', title:'Rate: Keynote', agenda_item_id:'b'.repeat(32), status:'open', submitted:false, questions:[
    {id:'q1', type:'rating', prompt:'How would you rate this session?', required:true},
    {id:'q2', type:'nps', prompt:'Recommend?'},
    {id:'q3', type:'text', prompt:'Anything else?'}]};
  const state = {now:100, question:null, surveys:[survey]};
  const calls = [];
  const api = async (path, options) => { if (options?.body) { calls.push(options.body); return {receipt:{id:'r'}}; } return state; };
  await w.EngagementPlayer.refresh(api);
  const card = w.document.querySelector('#engagement-surveys .engagement-survey');
  assert.ok(card, 'survey card is shown');
  assert.equal(w.document.getElementById('engagement-surveys').nextElementSibling.id, 'engagement-questions');
  assert.match(card.textContent, /SESSION RATING/);
  assert.equal(card.querySelectorAll('input[name="survey-run-1"]').length, 11);
  card.querySelector('textarea').value = 'Great talk';
  card.querySelector('form').dispatchEvent(new w.Event('submit', {cancelable:true}));
  assert.match(card.querySelector('[role=status]').textContent, /How would you rate/);
  assert.equal(calls.length, 0);
  await w.EngagementPlayer.refresh(api);
  assert.equal(w.document.querySelector('#engagement-surveys textarea').value, 'Great talk', 'a refresh keeps unsent answers');
  w.document.querySelectorAll('input[name="survey-run-0"]')[3].click();
  w.document.querySelectorAll('input[name="survey-run-1"]')[10].click();
  w.document.querySelector('#engagement-surveys form').dispatchEvent(new w.Event('submit', {cancelable:true}));
  await new Promise(resolve => setTimeout(resolve, 0));
  assert.equal(JSON.stringify(calls), JSON.stringify([{run_id:'run', answers:{q1:4, q2:10, q3:'Great talk'}}]));
  assert.match(w.document.querySelector('#engagement-surveys [role=status]').textContent, /Thank you/);
  assert.ok([...w.document.querySelectorAll('#engagement-surveys input')].every(input => input.disabled));
  state.surveys = [];
  await w.EngagementPlayer.refresh(api);
  assert.equal(w.document.getElementById('engagement-surveys'), null);
});
