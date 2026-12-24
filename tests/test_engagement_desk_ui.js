const {test} = require('node:test');
const assert = require('node:assert/strict');
const {readFileSync} = require('node:fs');
const {join} = require('node:path');
const {JSDOM} = require('jsdom');

const SCRIPTS = ['engagement-editor.js', 'engagement-import.js', 'engagement-desk.js'].map(name => readFileSync(join(__dirname, '../static', name), 'utf8'));
const plain = value => JSON.parse(JSON.stringify(value));
const settle = () => new Promise(resolve => setTimeout(resolve, 0));
const EMPTY = {revision:0, activities:[], runs:[]};
const QUESTION = {id:'q1', prompt:'Which one?', type:'single', options:['First', 'Second'], correct:[1], points:1};
const RUN = {id:'run', activity_id:'a', version:1, status:'open', delivered_question_ids:[],
  snapshot:{title:'Quiz night', kind:'quiz', questions:[QUESTION, {...QUESTION, id:'q2', prompt:'And now?'}]}};
const QA = [{id:'pending', text:'Where do we eat?', status:'pending', audience:'guest', votes:0}, {id:'public', text:'Where is lunch?', status:'approved', audience:'participant', votes:1}];
const activity = (id, kind, extra = {}) => {
  const draft = {id, title:`A ${kind}`, kind, questions:[QUESTION]}; return {id, draft, versions:[{version:1, snapshot:draft}], ...extra};
};

async function open(t, state = EMPTY, {write, read, options, tab} = {}) {
  const dom = new JSDOM('<main id="desk"></main>', {runScripts:'outside-only', pretendToBeVisual:true, url:'https://example.test/organizer'});
  const w = dom.window, writes = [], page = {w, writes, state, root:w.document.querySelector('#desk'), confirmed:[]};
  t.after(() => { w.EngagementDesk.clear(); w.close(); });
  page.allow = true; w.scrollTo = () => {}; w.confirm = text => { page.confirmed.push(text); return page.allow; };
  w.HTMLDialogElement.prototype.showModal = function () { this.setAttribute('open', ''); };
  w.HTMLDialogElement.prototype.close = function () { this.removeAttribute('open'); this.dispatchEvent(new w.Event('close')); };
  SCRIPTS.forEach(source => w.eval(source));
  page.mount = () => w.EngagementDesk.mount(page.root, read || (async () => page.state), async (path, body) => {
    writes.push(plain({path, body})); return write ? write(path, body, page) : page.state; }, options);
  page.button = (text, scope = w.document) => [...scope.querySelectorAll('button')].find(item => item.textContent === text || item.getAttribute('aria-label') === text);
  page.click = async (text, scope) => { const item = page.button(text, scope); assert.ok(item, `button "${text}"`); item.click(); await settle(); await settle(); };
  page.fill = (selector, value, index = 0) => { const item = page.root.querySelectorAll(selector)[index]; item.value = value; item.dispatchEvent(new w.Event('input', {bubbles:true})); return item; };
  page.pick = (selector, value) => { const item = w.document.querySelector(selector); if (value === undefined) item.click(); else { item.value = value; item.dispatchEvent(new w.Event('change', {bubbles:true})); } };
  page.create = async kind => { page.root.querySelector(`.eng-create-item[data-kind=${kind}]`).click(); await settle(); };
  await page.mount();
  if (tab) { page.root.querySelector(`[data-tab=${tab}]`).click(); await settle(); }
  return page;
}
async function write(page, title = 'Knowledge check') {
  page.fill('[name=title]', title); page.fill('[name=prompt]', 'Choose one'); page.fill('[name=option]', 'First', 0); page.fill('[name=option]', 'Second', 1);
}

test('a quiz is written with ticks instead of option numbers', async t => {
  const page = await open(t); await page.create('quiz'); await write(page);
  await page.click('Save draft'); assert.equal(page.writes.length, 0); assert.match(page.root.textContent, /Tick the correct answer/);
  page.pick('[aria-label="Answer 2 is correct"]'); page.fill('[name=points]', '3'); page.fill('[name=explanation]', 'This is why.');
  await page.click('Save draft');
  const {action, payload, request_id} = page.writes[0].body;
  assert.equal(action, 'save'); assert.equal(payload.kind, 'quiz'); assert.match(request_id, /^[0-9a-f]{32}$/);
  assert.deepEqual(payload.questions, [{type:'single', prompt:'Choose one', options:['First', 'Second'], points:3, correct:[1], explanation:'This is why.'}]);
  assert.deepEqual(payload.audiences, ['participant']); assert.deepEqual(payload.plan, {mode:'manual', seconds:20, reveal:false, pause:8});
});

test('an empty answer row is dropped and the tick stays on its answer', async t => {
  const page = await open(t); await page.create('quiz'); await write(page); await page.click('Add answer'); page.fill('[name=option]', 'Third', 2);
  page.pick('[aria-label="Answer 3 is correct"]'); page.fill('[name=option]', '', 1); await page.click('Save draft');
  assert.deepEqual(page.writes[0].body.payload.questions[0].options, ['First', 'Third']); assert.deepEqual(page.writes[0].body.payload.questions[0].correct, [1]);
});

test('a poll has no correct answers and a missing title is explained', async t => {
  const page = await open(t); await page.create('poll'); assert.equal(page.root.querySelector('[name=correct]'), null);
  await page.click('Save draft'); assert.match(page.root.textContent, /Give this poll a name/); assert.equal(page.writes.length, 0);
});

test('questions can be duplicated, reordered and removed after a confirmation', async t => {
  const page = await open(t); await page.create('poll'); await write(page); await page.click('Duplicate question');
  page.fill('[name=prompt]', 'Second question'); await page.click('Move earlier');
  const prompts = () => [...page.root.querySelectorAll('.eng-list-item:not([data-key=settings]) strong')].map(item => item.textContent);
  page.allow = false; await page.click('Remove question'); assert.deepEqual(prompts(), ['Second question', 'Choose one']);
  page.allow = true; await page.click('Remove question'); await page.click('Save draft');
  assert.deepEqual(page.writes[0].body.payload.questions.map(item => item.prompt), ['Choose one']);
});

test('the phone preview hides the answer until it is asked for and sends nothing', async t => {
  const page = await open(t); await page.create('quiz'); await write(page); page.pick('[aria-label="Answer 2 is correct"]'); page.fill('[name=explanation]', 'A helpful explanation.');
  const preview = page.root.querySelector('.eng-preview'); assert.match(preview.textContent, /Choose one/); assert.doesNotMatch(preview.textContent, /helpful/);
  assert.equal(preview.querySelector('.eng-right'), null); preview.querySelector('[value=answer]').click();
  assert.equal(preview.querySelector('.eng-right').textContent, 'Second'); assert.match(preview.textContent, /helpful/); assert.equal(page.writes.length, 0);
});

test('Autopilot and guests are chosen in the timing pane', async t => {
  const page = await open(t); await page.create('poll'); await write(page); page.root.querySelector('[data-key=settings]').click(); page.pick('[value=autopilot]');
  page.pick('[name=plan-seconds]', '30'); [...page.root.querySelectorAll('.eng-toggle')].find(item => item.textContent.startsWith('Guests')).querySelector('input').click();
  await page.click('Save draft'); const {payload} = page.writes[0].body;
  assert.deepEqual(payload.plan, {mode:'autopilot', seconds:30, reveal:false, pause:8}); assert.deepEqual(payload.audiences, ['participant', 'guest']);
});

test('Save and make ready saves, then publishes the saved activity', async t => {
  const saved = {revision:1, runs:[], activities:[{...activity('new', 'poll'), versions:[]}]};
  const page = await open(t, EMPTY, {write:async (path, body, self) => (self.state = saved)}); await page.create('poll'); await write(page); await page.click('Save and make ready');
  assert.deepEqual(page.writes.map(item => item.body.action), ['save', 'publish']); assert.equal(page.writes[1].body.payload.activity_id, 'new');
  assert.equal(page.root.querySelector('.eng-editor'), null); assert.equal(page.root.querySelector('[role=status]').textContent, 'Ready to start.');
});

test('an uncertain save is tried again with the same request ID and nothing else goes first', async t => {
  const page = await open(t, EMPTY, {write:async (path, body, self) => { if (self.writes.length === 1) throw new Error('Network disconnected'); return self.state; }});
  await page.create('poll'); await write(page); await page.click('Save draft'); assert.match(page.root.textContent, /Network disconnected/);
  page.fill('[name=title]', 'Changed'); await page.click('Save draft'); assert.equal(page.writes.length, 1); assert.equal(page.w.EngagementDesk.canLeave(), false);
  await page.click('Try again'); assert.deepEqual(page.writes[1], page.writes[0]);
});

test('what is typed while a save is on its way is kept and marked unsaved', async t => {
  let finish; const stored = {id:'new', title:'Knowledge check', kind:'poll', questions:[{id:'q9', type:'single', prompt:'Choose one', options:['First', 'Second'], correct:[]}]};
  const page = await open(t, EMPTY, {write:(path, body, self) => new Promise(resolve => { finish = () => resolve(self.state = {...EMPTY, revision:self.writes.length, activities:[{id:'new', draft:stored, versions:[]}]}); })});
  await page.create('poll'); await write(page); await page.click('Save draft'); page.fill('[name=prompt]', 'Choose one now'); finish(); await settle(); await settle();
  assert.equal(page.root.querySelector('[name=prompt]').value, 'Choose one now'); assert.match(page.root.textContent, /newest changes are not saved yet/); assert.match(page.root.querySelector('.eng-saved').textContent, /Unsaved/);
  await page.click('Save draft'); finish(); await settle(); await settle();
  assert.equal(page.writes[1].body.payload.id, 'new'); assert.equal(page.writes[1].body.payload.questions[0].id, 'q9'); assert.equal(page.root.querySelector('.eng-saved').textContent, 'Saved');
});

test('a refused publish is not reported as ready and the editor stays open', async t => {
  const page = await open(t, EMPTY, {write:async (path, body, self) => { if (body.action === 'publish') throw Object.assign(new Error('Someone else made a change.'), {status:409});
    return (self.state = {...EMPTY, revision:1, activities:[{...activity('new', 'poll'), versions:[]}]}); }});
  await page.create('poll'); await write(page); await page.click('Save and make ready');
  assert.match(page.root.textContent, /Someone else made a change/); assert.doesNotMatch(page.root.textContent, /Ready to start/); assert.ok(page.root.querySelector('.eng-editor'));
});

test('switching the kind back and forth keeps the ticks, and imports stop at 100 questions', async t => {
  const page = await open(t); await page.create('quiz'); await write(page); page.pick('[aria-label="Answer 2 is correct"]');
  page.root.querySelector('[data-key=settings]').click(); page.root.querySelector('[value=poll]').click(); page.root.querySelector('[value=quiz]').click();
  page.root.querySelectorAll('.eng-list-item')[1].click(); assert.equal(page.root.querySelector('[aria-label="Answer 2 is correct"]').checked, true);
  await page.click('Import'); const dialog = page.w.document.querySelector('dialog');
  dialog.querySelector('[name=source]').value = Array.from({length:100}, (_, at) => `${at + 1}. Question ${at}?\nA) Yes *\nB) No`).join('\n');
  dialog.querySelector('form').dispatchEvent(new page.w.Event('submit', {bubbles:true, cancelable:true})); await settle(); await page.click('Add 100 to the draft');
  assert.equal(page.root.querySelectorAll('.eng-list-item').length, 101); assert.match(page.root.textContent, /99 of 100 were added/);
});

test('unsaved work survives a refresh and is not discarded without asking', async t => {
  const page = await open(t, {...EMPTY, runs:[RUN]}, {tab:'prepare'}); await page.create('poll'); page.fill('[name=title]', 'Unfinished');
  page.state = {...page.state, revision:9}; await page.mount(); assert.equal(page.root.querySelector('[name=title]').value, 'Unfinished');
  page.allow = false; await page.click('All activities'); assert.equal(page.root.querySelector('[name=title]').value, 'Unfinished'); assert.equal(page.w.EngagementDesk.canLeave(), false);
  page.allow = true; assert.equal(page.w.EngagementDesk.canLeave(), true);
});

test('another organizer’s newer draft is not overwritten without asking', async t => {
  const page = await open(t, {...EMPTY, activities:[activity('a', 'poll')]}); await page.click('Edit'); page.fill('[name=title]', 'Mine');
  const other = activity('a', 'poll'); other.draft = {...other.draft, title:'Theirs'}; page.state = {...page.state, revision:2, activities:[other]}; await page.mount();
  page.allow = false; await page.click('Save draft'); assert.equal(page.writes.length, 0); assert.match(page.confirmed.pop(), /Someone else changed/);
});

test('quizzes off in Event basics stops new quizzes but not polls or a reveal', async t => {
  const run = {...RUN, active_question_id:'q1', delivered_question_ids:['q1'], delivery:{id:'d', status:'closed'}};
  const page = await open(t, {...EMPTY, quiz_enabled:false, activities:[activity('q', 'quiz'), activity('p', 'poll')], runs:[run]}, {tab:'prepare'});
  assert.match(page.root.textContent, /Quizzes are off in Event basics/); assert.equal(page.root.querySelector('[data-kind=quiz]').disabled, true);
  const start = title => page.button('Start', [...page.root.querySelectorAll('.eng-item')].find(item => item.textContent.includes(title)));
  assert.equal(start('A quiz').disabled, true); assert.equal(start('A poll').disabled, false);
  page.root.querySelector('[data-tab=run]').click();
  assert.equal(page.button('Send again').disabled, true); assert.equal(page.button('Send next question').disabled, true); assert.equal(page.button('Show the answer').disabled, false);
});

test('a question is sent with the chosen time and reveal', async t => {
  const page = await open(t, {...EMPTY, revision:3, runs:[RUN]}); page.pick('[name=duration]', '45');
  [...page.root.querySelectorAll('.eng-toggle')].find(item => item.textContent.includes('when time ends')).querySelector('input').click(); await page.click('Send first question');
  assert.deepEqual(page.writes[0].body.payload, {run_id:'run', question_id:'q1', duration:45, auto_reveal:true}); assert.equal(page.writes[0].body.revision, 3);
});

test('Autopilot can start now or at a set time and offers a way back to manual', async t => {
  const page = await open(t, {...EMPTY, runs:[RUN]}); await page.click('Use Autopilot'); const dialog = page.w.document.querySelector('dialog'); assert.match(dialog.textContent, /2 questions/);
  dialog.querySelector('form').dispatchEvent(new page.w.Event('submit', {bubbles:true, cancelable:true})); await settle(); await settle();
  assert.deepEqual(page.writes[0].body, {...page.writes[0].body, action:'start_autopilot', payload:{run_id:'run', hall:true}});
  const at = Date.now() / 1000 + 600;
  page.state = {...EMPTY, revision:1, runs:[{...RUN, autopilot:{status:'running', starts_at:at, queue:[{question_id:'q1', opens_at:at, ends_at:at + 20}]}}]}; await page.mount();
  assert.match(page.root.textContent, /Starts at/); assert.ok(page.button('Start now')); assert.ok(page.button('Cancel the start time')); assert.equal(page.button('Send first question'), undefined);
});

test('controls name the question they were meant for, and the round is followed while someone searches', async t => {
  const pilot = at => ({...RUN, active_question_id:`q${at}`, delivered_question_ids:['q1', 'q2'].slice(0, at), delivery:{id:`d${at}`, status:'open', ends_at:Date.now() / 1000 + 60},
    autopilot:{status:'running', queue:[{question_id:'q3', opens_at:Date.now() / 1000 + 70, ends_at:Date.now() / 1000 + 90}]}});
  const page = await open(t, {...EMPTY, qa:QA, runs:[pilot(1)]}); const search = page.root.querySelector('[name=qa-search]'); search.focus();
  page.state = {...EMPTY, revision:1, qa:QA, runs:[pilot(2)]}; await page.mount();
  assert.equal(page.w.document.activeElement, search); assert.match(page.root.querySelector('.eng-stage').textContent, /And now/);
  await page.click('End now'); assert.deepEqual(page.writes[0].body.payload, {run_id:'run', step:'d2:open'});
});

test('live answers are counted without inventing a breakdown', async t => {
  const live = {...RUN, active_question_id:'q1', delivered_question_ids:['q1'], delivery:{id:'d', status:'open'}};
  const page = await open(t, {...EMPTY, runs:[{...live, analytics:{respondents:3, denominator:3, distribution:null, suppressed_below:5}}]});
  assert.match(page.root.textContent, /3 answers/); assert.match(page.root.textContent, /breakdown appears from 5/); assert.equal(page.root.querySelector('.eng-bar b'), null);
  page.state = {...EMPTY, runs:[{...live, analytics:{respondents:5, denominator:5, distribution:[3, 2], suppressed_below:5}}]}; await page.mount();
  assert.deepEqual([...page.root.querySelectorAll('.eng-bar b')].map(item => item.textContent), ['3 · 60%', '2 · 40%']);
  page.state = {...EMPTY, runs:[{...live, delivery:{id:'d', status:'closed'}}]}; await page.mount(); assert.ok(page.button('Show the answer'));
});

test('the hall is a switch on the live card', async t => {
  const page = await open(t, {...EMPTY, runs:[{...RUN, delivery:{id:'d', status:'open'}, active_question_id:'q1', delivered_question_ids:['q1']}]});
  [...page.root.querySelectorAll('.eng-toggle')].find(item => item.textContent.startsWith('Show on the hall')).querySelector('input').click(); await settle();
  assert.equal(page.writes[0].body.action, 'share_hall'); assert.equal(page.writes[0].body.payload.share, true);
});

test('audience questions can be approved, combined, filtered and searched', async t => {
  const page = await open(t, {...EMPTY, qa:QA}, {tab:'run'}), list = () => page.root.querySelector('[data-qa-list]');
  assert.match(list().textContent, /Where do we eat/); assert.doesNotMatch(list().querySelector('article > p').textContent, /lunch/);
  await page.click('Approve question'); assert.deepEqual(page.writes[0].body.payload, {id:'pending', decision:'approve'});
  page.pick('[name=merge-target]', 'public'); await page.click('Combine questions'); assert.deepEqual(page.writes[1].body.payload, {id:'pending', target_id:'public'});
  page.pick('[name=qa-filter]', 'all'); assert.equal(list().querySelectorAll('article').length, 2); page.fill('[name=qa-search]', 'lunch'); assert.equal(list().querySelectorAll('article').length, 1);
});

test('an unfinished public answer survives a refresh', async t => {
  const page = await open(t, {...EMPTY, qa:QA}, {tab:'run'}); page.pick('[name=qa-filter]', 'approved'); page.fill('[name=answer]', 'My unfinished reply');
  page.state = {...EMPTY, revision:4, qa:[...QA, {...QA[1], id:'x'}]}; await page.mount(); assert.equal([...page.root.querySelectorAll('[name=answer]')].filter(item => item.value === 'My unfinished reply').length, 1);
});

test('finished activities keep their results and download', async t => {
  const run = {...RUN, id:'f'.repeat(32), status:'completed', question_analytics:[{question_id:'q1', respondents:6, denominator:6, distribution:[4, 2], suppressed_below:5}]};
  const page = await open(t, {...EMPTY, runs:[run]}, {tab:'results'}); let downloaded; page.w.EM = {download:async path => { downloaded = path; }};
  assert.match(page.root.textContent, /6 answers/); assert.match(page.root.textContent, /First4 · 67%/);
  await page.click('Download results'); assert.equal(downloaded, '/api/desk/engagement/analytics.csv?run_id=' + 'f'.repeat(32));
});

test('drafts can be archived and older questions copied with their digest', async t => {
  const state = {...EMPTY, activities:[activity('a', 'poll', {versions:[]})]};
  const page = await open(t, state, {read:async path => path.endsWith('legacy-preview') ? {quiz:{runs:2, answer_entries:8},
    audience:{packs:1, draft_packs:1, drafts:[{id:'p', title:'Old poll', question_count:2, digest:'b'.repeat(64)}]}} : state});
  await page.click('Archive'); assert.deepEqual(page.writes[0].body.payload, {activity_id:'a', archive:true});
  await page.click('Find older question packs'); assert.match(page.root.textContent, /2 earlier quiz rounds with 8 saved answers/); assert.match(page.root.textContent, /Nothing was changed/);
  await page.click('Copy draft'); assert.deepEqual(page.writes[1].body, {...page.writes[1].body, action:'copy_legacy_pack', payload:{pack_id:'p', source_digest:'b'.repeat(64)}});
});

test('a question list is read without AI', async t => {
  const {w} = await open(t), parse = text => plain(w.EngagementImport.parse(text));
  assert.deepEqual(parse('1. Largest planet?\nA) Mars\nB) Jupiter *\n\n2) Pick two\n- Red\n- Blue\n- Green\nAnswer: A, C\nExplanation: Because.\n\nQ3. The sky is blue.\nAnswer: True\n\nWho was first?\n[ ] Ann\n[x] Ben'), [
    {prompt:'Largest planet?', type:'single', options:['Mars', 'Jupiter'], correct:[1]},
    {prompt:'Pick two', explanation:'Because.', type:'multi', options:['Red', 'Blue', 'Green'], correct:[0, 2]},
    {prompt:'The sky is blue.', type:'true_false', correct:[0]}, {prompt:'Who was first?', type:'single', options:['Ann', 'Ben'], correct:[1]}]);
  assert.deepEqual(parse('Question,Option 1,Option 2,Correct,Explanation\n"One, or two?",One,Two,B,Why not'), [{prompt:'One, or two?', explanation:'Why not', type:'single', options:['One', 'Two'], correct:[1]}]);
  assert.equal(w.EngagementImport.plain('WEBVTT\n\n1\n00:01.000 --> 00:02.000\n<v Ann>Hello there'), 'Ann: Hello there'); assert.deepEqual(parse('Just a sentence.'), []);
});

test('AI suggestions need consent, are reviewed first and stay an unsaved draft', async t => {
  const questions = ['Keep me?', 'Drop me?'].map(prompt => ({type:'single', prompt, options:['A', 'B'], correct:[0], evidence:'Source text'}));
  const page = await open(t, EMPTY, {options:{ai:true}, write:async () => ({title:'Suggested', kind:'quiz', questions, dropped:1})}); await page.create('import');
  const dialog = page.w.document.querySelector('dialog'), submit = async () => { dialog.querySelector('form').dispatchEvent(new page.w.Event('submit', {bubbles:true, cancelable:true})); await settle(); await settle(); };
  dialog.querySelector('[value=extract]').click(); dialog.querySelector('[name=source]').value = 'Source text'; await submit(); assert.equal(page.writes.length, 0);
  dialog.querySelector('.eng-toggle input').click(); await submit();
  assert.deepEqual(page.writes[0], {path:'/api/desk/engagement-ai', body:{source:'Source text', count:8, kind:'quiz', mode:'extract', disclose:true}});
  assert.match(dialog.textContent, /Check every answer/); assert.match(dialog.textContent, /1 more suggestion was left out/);
  dialog.querySelectorAll('.eng-proposal input')[1].click(); await page.click('Add 1 to the draft');
  assert.equal(page.root.querySelector('[name=title]').value, 'Suggested'); assert.equal(page.root.querySelector('[name=prompt]').value, 'Keep me?');
  assert.match(page.root.textContent, /Unsaved changes/); assert.equal(page.writes.length, 1, 'AI output must not be saved or made ready automatically');
});
