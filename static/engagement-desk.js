/* The Organizer's Engagement area: Prepare, Run and Results.
   Every change goes through the scoped server API as one replay-safe command. */
(function () {
  'use strict';
  const path = '/api/desk/engagement';
  const editorApi = window.EngagementEditor;
  const {element, icon, button, tile, field, toggle, select, duration, timeItems} = editorApi.kit;
  const {ask, planOf, roundSeconds, choicesOf, KINDS} = editorApi;
  const TEST_NAMES = {warmup:'Warm-up', post:'Post-test'};
  const LIVE = ['open', 'paused'];
  let root, state, read, write, capabilities = {}, generation = 0, busy = false, reading = false, pending = null;
  let tab = null, editing = null, editor = null, baseline = '', filter = 'all', showArchived = false, offset = 0, ticker = null, drawn = '', crossed = '';
  let answerDrafts = {}, nextTiming = {}, qaFilter = 'pending', qaSearch = '', legacyText = '', legacyDrafts = [];

  function identifier() {
    const bytes = new Uint8Array(16); crypto.getRandomValues(bytes);
    return [...bytes].map(value => value.toString(16).padStart(2, '0')).join('');
  }
  function clear() {
    generation++; busy = false; reading = false; pending = null; editing = null; editor = null; tab = null; drawn = ''; crossed = '';
    answerDrafts = {}; nextTiming = {}; qaFilter = 'pending'; qaSearch = ''; legacyText = ''; legacyDrafts = [];
    clearInterval(ticker); ticker = null;
    if (root) { root.classList.remove('eng'); root.replaceChildren(); } root = null; state = null;
  }
  function notify(text, retry = false) {
    const notice = root?.querySelector('[role=status]'); if (!notice) return;
    notice.replaceChildren(document.createTextNode(text)); notice.hidden = !text;
    if (retry) notice.append(button('Try again', () => send(), {compact:true}));
  }
  function canLeave(includeAnswers = false) {
    if (pending || busy) { notify('The last change may not have been saved. Try it again before leaving.', !busy); return false; }
    if ((editor?.isDirty() || (includeAnswers && Object.values(answerDrafts).some(value => value.trim()))) && !confirm('Leave without saving your changes?')) return false;
    return true;
  }
  const now = () => Date.now() / 1000 + offset;
  function accept(latest) { state = latest; if (latest.now) offset = latest.now - Date.now() / 1000; }

  async function refresh() {
    if (busy || reading || !root || !state) return;
    reading = true; const stamp = generation;
    try { const latest = await read(path); if (stamp === generation && !busy) { accept(latest); redraw(false); } }
    catch (_) { /* Keep the last known state during a disconnect. */ }
    finally { if (stamp === generation) reading = false; }
  }
  /* The body is kept until the server answers, so a retry after a lost
     connection can never apply the same change twice. */
  async function send(after) {
    if (busy || !pending) return false;
    const stamp = generation; busy = true; notify('Saving…');
    if (after) pending.after = after;
    const {body} = pending;
    try {
      const result = await write(path, body);
      if (stamp !== generation) return false;
      const done = pending.after; pending = null; accept(result); notify(''); done?.(); redraw(true); return true;
    } catch (error) {
      if (stamp !== generation) return false;
      const refused = error?.status >= 400 && error?.status < 500;
      if (refused) pending = null;
      notify(error?.message || 'The connection was lost. This may not have been saved.', !refused);
      if (error?.status === 409) { busy = false; await refresh(); }
      return false;
    } finally { if (stamp === generation) busy = false; }
  }
  function command(action, payload, after) {
    if (busy) return Promise.resolve(false);
    if (pending) { notify('The last change may not have been saved. Try it again first.', true); return Promise.resolve(false); }
    pending = {body:{action, payload, revision:state.revision, request_id:identifier()}};
    return send(after);
  }

  /* ---------- shell ---------- */
  const openRuns = () => (state.runs || []).filter(run => run.status === 'open');
  const waiting = () => (state.qa || []).filter(item => item.status === 'pending').length;
  const kindOn = kind => kind === 'quiz' ? state.quiz_enabled !== false && state.modules?.quiz !== false : state.modules?.engagement !== false;
  function go(next) {
    if (next === tab && !editing) return;
    if (editing && !canLeave()) return;
    editing = null; editor = null; tab = next; notify(''); redraw(true);
  }
  function build() {
    root.classList.add('eng');
    const tabs = element('div', null, 'eng-tabs'); tabs.setAttribute('role', 'tablist'); tabs.setAttribute('aria-label', 'Engagement');
    const notice = element('p', null, 'eng-notice'); notice.setAttribute('role', 'status'); notice.hidden = true;
    const panel = element('div', null, 'eng-panel'); panel.id = 'eng-panel'; panel.setAttribute('role', 'tabpanel');
    const items = [['prepare', 'Prepare'], ['run', 'Run'], ['results', 'Results']];
    items.forEach(([key, label], index) => {
      const item = element('button', null, 'eng-tab'); item.type = 'button'; item.dataset.tab = key; item.setAttribute('role', 'tab'); item.setAttribute('aria-controls', 'eng-panel');
      item.append(document.createTextNode(label), element('span', '', 'eng-badge'));
      item.addEventListener('click', () => go(key));
      item.addEventListener('keydown', event => {
        const step = event.key === 'ArrowRight' ? 1 : event.key === 'ArrowLeft' ? -1 : 0; if (!step) return;
        event.preventDefault(); const next = items[(index + step + items.length) % items.length][0];
        go(next); root?.querySelector(`[data-tab=${tab}]`)?.focus();
      });
      tabs.append(item);
    });
    root.replaceChildren(tabs, notice, panel);
    clearInterval(ticker); ticker = setInterval(tick, 500);
  }
  function redraw(force) {
    if (!root || !state) return;
    tab ||= openRuns().length ? 'run' : 'prepare';
    const live = openRuns().length, pendingQuestions = waiting();
    root.querySelectorAll('[data-tab]').forEach(item => {
      const on = item.dataset.tab === tab; item.setAttribute('aria-selected', String(on)); item.tabIndex = on ? 0 : -1;
      const badge = item.querySelector('.eng-badge'), text = item.dataset.tab === 'run' ? [live && `${live} live`, pendingQuestions && `${pendingQuestions} to review`].filter(Boolean).join(' · ') : '';
      badge.textContent = text; badge.hidden = !text;
    });
    const panel = root.querySelector('#eng-panel');
    if (editing) { if (!editor) openEditor(panel); return; }
    const signature = tab + JSON.stringify({...state, now:null, revision:null});
    const active = panel.contains(document.activeElement) ? document.activeElement : null;
    if (!force && signature === drawn) return;
    if (!force && active && /^(INPUT|TEXTAREA|SELECT)$/.test(active.tagName) && active.type !== 'checkbox') {
      // Someone is typing beside the live card. Keep their field and still follow the round.
      const main = panel.querySelector('.eng-run-main');
      if (tab === 'run' && main && !main.contains(active)) { main.replaceWith(keepOpen(main, drawRunMain())); tick(); }
      return;
    }
    drawn = signature;
    const focus = active?.dataset?.focus || active?.textContent, scroll = window.scrollY;
    panel.replaceChildren(keepOpen(panel, {prepare:drawPrepare, run:drawRun, results:drawResults}[tab]()));
    if (active && focus) [...panel.querySelectorAll('button,input')].find(item => (item.dataset.focus || item.textContent) === focus)?.focus({preventScroll:true});
    if (active) window.scrollTo?.({top:scroll});
    tick();
  }
  function keepOpen(old, fresh) {
    const opened = new Set([...old.querySelectorAll('details[open][data-keep]')].map(item => item.dataset.keep));
    fresh.querySelectorAll('details[data-keep]').forEach(item => { if (opened.has(item.dataset.keep)) item.open = true; }); return fresh;
  }
  function card(title, text, className = '') {
    const node = element('section', null, 'card eng-card ' + className);
    if (title) node.append(element('h2', title)); if (text) node.append(element('p', text, 'eng-hint')); return node;
  }
  function pill(text, tone = '') { return element('span', text, 'ui-pill ' + tone); }

  /* ---------- Prepare ---------- */
  const latest = activity => activity.versions[activity.versions.length - 1];
  const changed = activity => activity.versions.length > 0 && JSON.stringify(latest(activity).snapshot) !== JSON.stringify(activity.draft);
  const countText = count => `${count} ${count === 1 ? 'question' : 'questions'}`;
  function describe(activity) {
    const questions = activity.questions || [], plan = planOf(activity);
    if (activity.kind === 'survey') return `${countText(questions.length)} · own pace`;
    return [countText(questions.length), `about ${duration(Math.max(5, Math.round(roundSeconds({...activity, questions}) / 5) * 5))}`, plan.mode === 'autopilot' ? 'Autopilot' : 'You send'].join(' · ');
  }
  function drawPrepare() {
    const view = element('div', null, 'eng-stack');
    const create = element('div', null, 'eng-create');
    for (const [kind, about] of [['quiz', 'Scored questions and a leaderboard'], ['poll', 'Ask the room and show the result'], ['survey', 'Feedback at everyone’s own pace']]) {
      const item = element('button', null, 'eng-create-item'); item.type = 'button'; item.disabled = !kindOn(kind); item.dataset.kind = kind;
      const words = element('span'); words.append(element('strong', `New ${KINDS[kind].toLowerCase()}`), element('small', kindOn(kind) ? about : 'Off in Event basics'));
      item.append(tile(kind), words); item.addEventListener('click', () => edit({kind})); create.append(item);
    }
    const bring = element('button', null, 'eng-create-item'); bring.type = 'button'; bring.disabled = !kindOn('quiz') && !kindOn('poll'); bring.dataset.kind = 'import';
    const words = element('span'); words.append(element('strong', 'Import questions'), element('small', capabilities.ai ? 'From a list or a transcript, with AI' : 'Paste a list or drop a file'));
    const mark = element('span', null, 'eng-tile eng-import'); mark.append(icon('import')); bring.append(mark, words);
    bring.addEventListener('click', () => importQuestions(kindOn('quiz') ? 'quiz' : 'poll', (items, meta) => edit({kind:meta.kind, title:meta.title, questions:items}, true), true)); create.append(bring);
    view.append(create);
    if (state.quiz_enabled === false) view.append(element('p', 'Quizzes are off in Event basics. Polls, surveys and audience questions still work.', 'eng-hint'));
    if (state.modules?.engagement === false) view.append(element('p', 'Audience engagement is off in Event basics. Only quizzes can run.', 'eng-hint'));
    const all = (state.activities || []).filter(item => showArchived || !item.archived);
    const library = card('Your activities');
    const kinds = [...new Set(all.map(item => item.draft.kind || 'poll'))];
    if (kinds.length > 1) library.append(editorApi.kit.segments('Show', [['all', 'All'], ...['quiz', 'poll', 'survey'].filter(kind => kinds.includes(kind)).map(kind => [kind, {quiz:'Quizzes', poll:'Polls', survey:'Surveys'}[kind]])],
      kinds.includes(filter) ? filter : 'all', value => { filter = value; redraw(true); }));
    const shown = all.filter(item => filter === 'all' || !kinds.includes(filter) || item.draft.kind === filter).slice().reverse();
    const list = element('div', null, 'eng-list');
    shown.forEach(activity => list.append(libraryRow(activity)));
    if (!shown.length) {
      const empty = element('div', null, 'eng-empty-state'); empty.append(element('strong', 'Nothing prepared yet'), element('p', 'Create a quiz, poll or survey above. Attendees see nothing until you start it.')); list.append(empty);
    }
    library.append(list);
    if ((state.activities || []).some(item => item.archived)) library.append(button(showArchived ? 'Hide archived' : 'Show archived', () => { showArchived = !showArchived; redraw(true); }, {compact:true}));
    view.append(library, drawLegacy()); return view;
  }
  function libraryRow(activity) {
    const row = element('article', null, 'eng-item'), draft = activity.draft, kind = draft.kind || latest(activity)?.snapshot?.kind || 'poll';
    const ready = activity.versions.length > 0, live = openRuns().some(run => run.activity_id === activity.id);
    const words = element('div', null, 'eng-item-text'); words.append(element('h3', draft.title), element('p', describe({...draft, kind})));
    const status = activity.archived ? pill('Archived', 'off') : live ? pill('Live', 'ok') : !ready ? pill('Draft', 'warn') : changed(activity) ? pill('Edited since ready', 'warn') : pill('Ready');
    const actions = element('div', null, 'eng-item-actions');
    if (activity.archived) actions.append(button('Restore', () => command('archive_draft', {activity_id:activity.id, archive:false}), {compact:true}));
    else {
      if (!ready) actions.append(button('Archive', () => command('archive_draft', {activity_id:activity.id, archive:true}), {compact:true}));
      actions.append(button('Edit', () => edit(draft), {compact:true}));
      if (!ready || changed(activity)) actions.append(button(ready ? 'Use the edits' : 'Make ready', () => command('publish', {activity_id:activity.id}), {compact:true}));
      if (ready) actions.append(button('Start', () => start(activity), {compact:true, style:'primary', glyph:'play', disabled:!kindOn(kind)}));
    }
    row.append(tile(kind), words, status, actions); return row;
  }
  function edit(draft, unsaved = false) { editing = {draft, unsaved}; editor = null; notify(''); redraw(true); }
  function openEditor(panel) {
    baseline = editing.draft.id ? JSON.stringify(editing.draft) : '';
    editor = editorApi.mount(panel, {draft:editing.draft, unsaved:editing.unsaved, notify, kinds:['quiz', 'poll', 'survey'].filter(kind => kindOn(kind) || kind === editing.draft.kind),
      close:() => { if (canLeave()) { editing = null; editor = null; drawn = ''; notify(''); redraw(true); } },
      importer:(kind, insert) => importQuestions(kind, insert), save:saveDraft});
  }
  async function saveDraft(payload, ready, accepted) {
    const stored = payload.id && state.activities.find(item => item.id === payload.id)?.draft;
    if (stored && JSON.stringify(stored) !== baseline && !confirm('Someone else changed this activity while you were editing. Replace their version with yours?')) return false;
    const before = new Set(state.activities.map(item => item.id));
    let saved = null; const said = text => { if (root) notify(editor?.isDirty() ? `${text} Your newest changes are not saved yet.` : text); };
    if (!await command('save', payload, () => {
      saved = state.activities.find(item => payload.id ? item.id === payload.id : !before.has(item.id));
      if (saved && editor) { accepted(saved.draft); baseline = JSON.stringify(saved.draft); }
      said('Draft saved.');
    })) return false;
    if (!ready || !saved) return true;
    return command('publish', {activity_id:saved.id}, () => {
      if (editor && !editor.isDirty()) { editing = null; editor = null; }
      said('Ready to start.');
    });
  }
  function importQuestions(kind, use, fresh = false) {
    return window.EngagementImport.open({kind, fresh, ai:!!capabilities.ai, kinds:['quiz', 'poll'].filter(kindOn), use,
      draft:body => write('/api/desk/engagement-ai', body)});
  }
  async function start(activity) {
    const draft = latest(activity).snapshot || activity.draft, plan = planOf(draft), version = activity.versions.length;
    const finishedWarmup = state.runs.some(run => run.activity_id === activity.id && run.test === 'warmup' && run.status !== 'open');
    const choice = await ask({title:`Start “${draft.title || activity.draft.title}”`, confirm:'Start', text:changed(activity) ? 'You have edits that are not in use yet. This starts the version you last made ready.' : '',
      build:values => {
        const body = element('div', null, 'eng-stack'); values.how = 'live'; values.minutes = draft.kind === 'survey' ? '' : '5';
        const minutes = element('input'); minutes.type = 'number'; minutes.name = 'minutes'; minutes.min = '1'; minutes.max = '10080'; minutes.value = values.minutes;
        minutes.addEventListener('input', () => { values.minutes = minutes.value; });
        const time = field('Close after how many minutes?', minutes, 'Leave empty to close it yourself.');
        if (draft.kind === 'quiz') {
          time.hidden = true;
          const about = element('p', '', 'eng-hint'), text = {live:plan.mode === 'autopilot' ? 'One question at a time. Autopilot starts when you say so.' : 'One question at a time, sent by you.',
            warmup:'Everyone answers all questions at their own pace. It does not score.', post:'The same questions again after the warm-up. These points count.'};
          about.textContent = text.live;
          body.append(editorApi.kit.segments('How to run it', [['live', 'Live round'], ['warmup', 'Warm-up'], ...(finishedWarmup ? [['post', 'Post-test']] : [])], 'live',
            value => { values.how = value; time.hidden = value === 'live'; about.textContent = text[value]; }), about, time);
        } else if (draft.kind === 'survey') body.append(time);
        else body.append(element('p', 'Nothing is sent until you send the first question.', 'eng-hint'));
        return body;
      }});
    if (!choice || !root) return;
    const paced = draft.kind === 'survey' || choice.how !== 'live', minutes = paced && choice.minutes !== '' ? Number(choice.minutes) : null;
    if (minutes !== null && !(Number.isInteger(minutes) && minutes >= 1 && minutes <= 10080)) { notify('Enter whole minutes from 1 to 10080, or leave it empty.'); return; }
    command('open_run', {activity_id:activity.id, version, ...(choice.how === 'live' ? {} : {test:choice.how}), ...(minutes === null ? {} : {minutes})}, () => { tab = 'run'; });
  }
  function drawLegacy() {
    const node = element('details', null, 'card eng-card eng-legacy'); node.dataset.keep = 'legacy'; node.append(element('summary', 'Bring in older questions'));
    node.append(element('p', 'Copy questions from the earlier Quiz and Audience questions screens. The originals and their results stay as they are.', 'eng-hint'));
    const actions = element('div', null, 'eng-actions');
    if (kindOn('quiz') && !state.legacy_imports?.quiz_bank) actions.append(button('Copy quiz questions', () => {
      if (confirm('Copy the earlier quiz questions into new drafts?')) command('copy_quiz_bank', {});
    }));
    actions.append(button('Find older question packs', async () => {
      const stamp = generation; legacyText = 'Checking…'; redraw(true);
      try {
        const {quiz, audience} = await read('/api/desk/engagement/legacy-preview');
        legacyText = `${quiz.runs} earlier quiz rounds with ${quiz.answer_entries ?? 0} saved answers, and ${audience.packs} question packs (${audience.draft_packs} drafts). Nothing was changed.`;
        if (quiz.archive_runs) legacyText += ` Reset history holds ${quiz.archive_runs} more rounds and ${quiz.archive_answer_entries} answers.`;
        legacyDrafts = audience.drafts || [];
      } catch (error) { legacyText = error?.message || 'Older questions are unavailable.'; }
      if (stamp === generation) redraw(true);
    }));
    node.append(actions); if (legacyText) node.append(element('p', legacyText));
    legacyDrafts.forEach(item => {
      const row = element('div', null, 'eng-line'); row.append(element('span', `${item.title} · ${countText(item.question_count)}`), button('Copy draft', () => {
        if (confirm(`Copy “${item.title}” into a new draft?`)) command('copy_legacy_pack', {pack_id:item.id, source_digest:item.digest});
      }, {compact:true})); node.append(row);
    });
    return node;
  }

  /* ---------- Run ---------- */
  const autopilot = run => ['running', 'paused'].includes(run.autopilot?.status) && run.autopilot.queue?.length > 0;
  const clock = seconds => new Date(seconds * 1000).toLocaleTimeString([], {hour:'2-digit', minute:'2-digit'});
  function drawRun() {
    const view = element('div', null, 'eng-run'), side = element('div', null, 'eng-stack');
    drawSpecials(side); side.prepend(drawQa()); view.append(drawRunMain(), side); return view;
  }
  function drawRunMain() {
    const main = element('div', null, 'eng-stack eng-run-main');
    const runs = openRuns(); runs.slice().sort((a, b) => LIVE.includes(b.delivery?.status) - LIVE.includes(a.delivery?.status)).forEach(run => main.append(run.snapshot.kind === 'survey' || run.test ? pacedCard(run) : liveCard(run)));
    const ready = (state.activities || []).filter(item => !item.archived && item.versions.length && !runs.some(run => run.activity_id === item.id));
    const next = card(runs.length ? 'Start another' : 'Nothing is running', ready.length ? '' : 'Prepare an activity and make it ready. It then appears here.');
    if (ready.length) { const list = element('div', null, 'eng-list'); ready.slice().reverse().forEach(activity => {
      const snapshot = latest(activity).snapshot || {}, kind = snapshot.kind || 'poll', row = element('article', null, 'eng-item'), words = element('div', null, 'eng-item-text');
      words.append(element('h3', activity.draft.title), element('p', describe({...activity.draft, ...snapshot, kind})));
      const actions = element('div', null, 'eng-item-actions'); actions.append(button('Start', () => start(activity), {compact:true, style:runs.length ? 'ghost' : 'primary', glyph:'play', disabled:!kindOn(kind)}));
      row.append(tile(kind), words, actions); list.append(row);
    }); next.append(list); } else next.append(button('Go to Prepare', () => go('prepare')));
    main.append(next); return main;
  }
  function timingFor(run, question) {
    const plan = planOf(run.snapshot), own = nextTiming[run.id] || {};
    const seconds = own.seconds !== undefined ? own.seconds : question?.seconds || plan.seconds;
    return {seconds, reveal:(own.reveal !== undefined ? own.reveal : plan.reveal) && !!seconds};
  }
  function resultBars(question, metrics, correct) {
    const labels = choicesOf(question), box = element('div', null, 'eng-bars'), counts = metrics?.distribution, total = metrics?.denominator || 0;
    labels.forEach((label, index) => {
      const row = element('div', null, 'eng-bar' + (correct && (question.correct || []).includes(index) ? ' eng-right' : '')), share = counts && total ? Math.round(counts[index] / total * 100) : 0;
      const name = element('span', label); if (correct && (question.correct || []).includes(index)) name.append(icon('check', 15));
      const track = element('i'); track.style.setProperty('--share', share + '%'); row.append(track, name);
      if (counts) row.append(element('b', `${counts[index]} · ${share}%`)); box.append(row);
    });
    return box;
  }
  function metricsText(metrics) {
    if (!metrics) return '';
    const parts = [`${metrics.respondents} ${metrics.respondents === 1 ? 'answer' : 'answers'}`];
    if (metrics.correct_count != null) parts.push(`${metrics.correct_count} correct`);
    if (metrics.average != null) parts.push(`average ${metrics.average}`);
    if (metrics.nps != null) parts.push(`net promoter score ${metrics.nps}`);
    if (metrics.median_seconds != null) parts.push(`typical answer in ${metrics.median_seconds} s`);
    return parts.join(' · ') + '.' + (!metrics.distribution && metrics.respondents < metrics.suppressed_below ? ` The breakdown appears from ${metrics.suppressed_below} answers.` : '');
  }
  function liveCard(run) {
    const node = card(null, null, 'eng-console'), delivery = run.delivery, status = delivery?.status, snapshot = run.snapshot, questions = snapshot.questions || [];
    node.dataset.runCard = run.id;
    const id = {run_id:run.id}, off = !kindOn(snapshot.kind || 'poll'), pilot = autopilot(run), paused = status === 'paused' || (pilot && run.autopilot.status === 'paused');
    const sent = run.delivered_question_ids || [], left = questions.filter(item => !sent.includes(item.id)), upNext = left[0];
    const active = questions.find(item => item.id === run.active_question_id), special = snapshot.prediction || snapshot.peoples_choice;
    const scheduled = pilot && !delivery && run.autopilot.starts_at;
    const head = element('header', null, 'eng-console-head'), words = element('div', null, 'eng-item-text');
    words.append(element('h2', snapshot.title), element('p', [KINDS[snapshot.kind] || 'Poll', questions.length > 1 ? `${sent.length} of ${questions.length} sent` : '', pilot ? 'Autopilot' : ''].filter(Boolean).join(' · ')));
    const label = scheduled ? pill(`Starts at ${clock(run.autopilot.starts_at)}`) : paused ? pill('Paused', 'warn') : status === 'open' ? pill('Answering', 'ok') : status === 'closed' ? pill('Closed, answer hidden', 'warn') : status === 'revealed' ? pill('Answer shown') : pilot ? pill('Get ready', 'ok') : pill('Not sent yet', 'warn');
    head.append(tile(snapshot.kind || 'poll'), words, label); node.append(head);
    if (active && delivery) {
      const stage = element('div', null, 'eng-stage'), text = element('div');
      text.append(element('p', `Question ${questions.indexOf(active) + 1}`, 'eng-label'), element('p', active.prompt, 'eng-stage-prompt'));
      stage.append(text); if (status === 'open' && delivery.ends_at) stage.append(ring(delivery)); node.append(stage);
      if (choicesOf(active).length) node.append(resultBars(active, run.analytics, true));
      node.append(element('p', metricsText(run.analytics) + (LIVE.includes(status) || status === 'closed' ? ' Only staff can see this now.' : ''), 'eng-hint'));
    }
    if (pilot && status !== 'open' && !paused) { const wait = element('p', '', 'eng-countdown'); wait.dataset.until = run.autopilot.queue[0].opens_at; wait.dataset.label = delivery ? 'Next question in' : 'First question in'; node.append(wait); }
    const main = element('div', null, 'eng-actions eng-main-actions'), act = (title, action, options = {}, payload = id) => button(title, () => command(action, payload), options);
    const here = {...id, step:delivery ? `${delivery.id}:${status}` : 'none'};
    const hold = () => button('Pause', () => {
      const next = openRuns().find(item => item.id !== run.id && autopilot(item) && item.autopilot.status === 'running');
      if (next && !confirm(`“${next.snapshot.title}” still starts at ${clock(next.autopilot.queue[0].opens_at)}, even while this is paused. Pause anyway?`)) return;
      command('pause_question', here);
    }, {glyph:'pause'});
    if (scheduled) main.append(act('Start now', 'skip_question', {style:'primary', glyph:'play', disabled:off}, here), act('Cancel the start time', 'stop_autopilot'));
    else if (paused) main.append(act('Resume', 'resume_question', {style:'primary', glyph:'play'}));
    else if (status === 'open') {
      main.append(pilot ? act('End now', 'skip_question', {style:'primary', glyph:'next'}, here) : act('Close question', 'close_question', {style:'primary'}, here), hold());
      if (delivery.ends_at) main.append(act('Add 15 seconds', 'extend_question', {}, {...here, seconds:15}));
    } else if (pilot) main.append(act('Next question now', 'skip_question', {style:'primary', glyph:'next', disabled:off}, here), hold());
    else {
      if (status === 'closed') main.append(snapshot.prediction ? act('Resolve from results', 'resolve_prediction', {style:'primary'}) : act(snapshot.kind === 'quiz' ? 'Show the answer' : 'Show the result', 'reveal_question', {style:'primary'}));
      if (upNext) {
        const auto = planOf(snapshot).mode === 'autopilot' && !special, style = status === 'closed' ? 'ghost' : 'primary';
        if (auto) main.append(button(sent.length ? 'Continue on Autopilot' : 'Start Autopilot', () => startPilot(run), {style, glyph:'play', disabled:off}));
        main.append(button(sent.length ? 'Send next question' : 'Send first question', () => sendQuestion(run, upNext), {style:auto ? 'ghost' : style, glyph:auto ? undefined : 'play', disabled:off}));
        if (!auto && !special && left.length > 1) main.append(button('Use Autopilot', () => startPilot(run), {glyph:'clock', disabled:off}));
      }
      if (status === 'closed' && !snapshot.prediction) main.append(button('Send again', () => {
        const timing = timingFor(run, active); command('resend_question', {...id, duration:timing.seconds, auto_reveal:timing.reveal});
      }, {disabled:off}));
    }
    if (pilot && !scheduled) main.append(act('Take over', 'stop_autopilot'));
    node.append(main);
    if (upNext && !pilot && !LIVE.includes(status)) {
      const box = element('div', null, 'eng-upnext'), timing = timingFor(run, upNext);
      box.append(element('p', 'Up next', 'eng-label'), element('p', upNext.prompt, 'eng-upnext-prompt'));
      const row = element('div', null, 'eng-row');
      row.append(field('Time to answer', select('duration', timeItems(timing.seconds, [['', 'No time limit']]), timing.seconds ? String(timing.seconds) : '', value => {
        nextTiming[run.id] = {...nextTiming[run.id], seconds:value ? Number(value) : null}; redraw(true); })));
      if (timing.seconds) row.append(toggle(snapshot.kind === 'quiz' ? 'Show the answer when time ends' : 'Show the result when time ends', timing.reveal, value => { nextTiming[run.id] = {...nextTiming[run.id], reveal:value}; }));
      box.append(row); node.append(box);
    }
    if (delivery) node.append(toggle('Show on the hall screen', run.hall_shared, value => command('share_hall', {...id, share:value}), 'The hall follows this activity until you turn it off.'));
    if (questions.length > 1) {
      const all = element('details', null, 'eng-all'); all.dataset.keep = 'all-' + run.id; all.append(element('summary', 'All questions'));
      questions.forEach((question, index) => {
        const row = element('div', null, 'eng-line'), used = sent.includes(question.id); row.append(element('span', `${index + 1}. ${question.prompt}`));
        if (used) { const done = element('small', question.id === run.active_question_id && LIVE.includes(status) ? 'Open now' : 'Sent'); row.append(done); }
        else if (!pilot) { const go = button('Send', () => sendQuestion(run, question), {compact:true, disabled:off || LIVE.includes(status)}); go.setAttribute('aria-label', `Send question ${index + 1}`); row.append(go); }
        all.append(row);
      }); node.append(all);
    }
    if (!LIVE.includes(status) && !pilot) node.append(button('Finish activity', () => {
      if (confirm(`Finish “${snapshot.title}”? You cannot continue it afterwards. Its answers are kept in Results.${status === 'closed' ? ' The last answer has not been shown and cannot be shown later.' : ''}`)) command('finish_run', id);
    }, {compact:true}));
    return node;
  }
  function sendQuestion(run, question) {
    const {seconds, reveal} = timingFor(run, question);
    return command('open_question', {run_id:run.id, question_id:question.id, duration:seconds, auto_reveal:reveal}, () => { delete nextTiming[run.id]; });
  }
  async function startPilot(run) {
    const sessions = (state.sessions || []).filter(item => /^\d{1,2}:\d{2}$/.test(item.time || ''));
    const plan = planOf(run.snapshot), sent = run.delivered_question_ids || [], left = run.snapshot.questions.filter(item => !sent.includes(item.id));
    const total = roundSeconds({...run.snapshot, questions:left});
    const choice = await ask({title:'Start Autopilot', confirm:'Start', text:`${countText(left.length)}, about ${duration(Math.round(total / 5) * 5)}. Each answer is shown for ${duration(plan.pause)} before the next question.`,
      build:values => {
        Object.assign(values, {when:'now', time:'', hall:true}); const body = element('div', null, 'eng-stack'), later = element('div', null, 'eng-row'); later.hidden = true;
        const time = element('input'); time.type = 'time'; time.name = 'start-time'; time.addEventListener('input', () => { values.time = time.value; });
        later.append(field('Start time today', time, 'Phones get no alert at a set time, so announce it.'));
        if (sessions.length) later.append(field('Or when a session begins', select('session', [['', 'Choose a session'], ...sessions.map((item, index) => [String(index), `${item.time} · ${item.title}`])], '', value => {
          if (value === '') return; time.value = sessions[Number(value)].time.padStart(5, '0'); values.time = time.value; })));
        body.append(editorApi.kit.segments('When', [['now', 'Now'], ['later', 'At a set time']], 'now', value => { values.when = value; later.hidden = value === 'now'; time.required = value !== 'now'; }), later,
          toggle('Show on the hall screen', true, value => { values.hall = value; }));
        return body;
      }});
    if (!choice || !root) return;
    let at = null;
    if (choice.when === 'later') {
      const [hour, minute] = choice.time.split(':').map(Number), day = new Date(now() * 1000); day.setHours(hour, minute, 0, 0); at = day.getTime() / 1000;
      if (!(at > now())) { notify('That time has already passed today. Choose a later time.'); return; }
    }
    command('start_autopilot', {run_id:run.id, hall:choice.hall, ...(at === null ? {} : {at})});
  }
  function ring(delivery) {
    const box = element('div', null, 'eng-ring'); box.dataset.until = delivery.ends_at; box.dataset.total = Math.max(1, delivery.ends_at - delivery.opened_at || 1);
    box.append(element('b'), element('small', 'seconds')); return box;
  }
  function pacedCard(run) {
    const count = run.respondents || 0, name = TEST_NAMES[run.test] || 'Survey', node = card(null, null, 'eng-console'), head = element('header', null, 'eng-console-head'), words = element('div', null, 'eng-item-text');
    node.dataset.runCard = run.id;
    words.append(element('h2', run.snapshot.title), element('p', `${name} · everyone answers at their own pace`));
    head.append(tile(run.snapshot.kind), words, pill(run.closes_at ? `Closes at ${clock(run.closes_at)}` : 'Open', 'ok'));
    node.append(head, element('p', `${count} ${count === 1 ? 'person has' : 'people have'} answered.`, 'eng-stage-prompt'));
    const actions = element('div', null, 'eng-actions');
    actions.append(button(`Close ${name.toLowerCase()}`, () => {
      if (confirm(`Close this ${name.toLowerCase()}? Nobody else can answer after this.${run.test === 'post' ? ' Its points then count on the leaderboard.' : ''}`)) command('finish_run', {run_id:run.id});
    }, {style:'primary'}));
    if (!run.test) actions.append(button('Download answers', () => download('survey.csv', run)));
    node.append(actions);
    const details = element('details'); details.dataset.keep = 'paced-' + run.id; details.append(element('summary', 'Results so far')); questionResults(details, run); node.append(details); return node;
  }
  function drawSpecials(side) {
    if (kindOn('survey')) {
      const node = card('Rate a session', 'A 1 to 5 rating and a comment, sent to participants and guests.');
      const rating = new Set(openRuns().map(run => run.snapshot.agenda_item_id).filter(Boolean)), sessions = state.sessions || [];
      if (!sessions.length) node.append(element('p', 'Add sessions to the agenda first.'));
      else {
        const choice = select('session-rating', [['', 'Choose a session'], ...sessions.map(item => [item.id, `${item.time ? item.time + ' · ' : ''}${item.title || 'Untitled session'}${rating.has(item.id) ? ' (open)' : ''}`])], '', value => { open.disabled = !value || rating.has(value); });
        choice.setAttribute('aria-label', 'Session to rate');
        const open = button('Open rating', () => command('open_session_rating', {agenda_item_id:choice.value}), {disabled:true}); node.append(choice, open);
      }
      side.append(node);
    }
    if (!state.judging) return;
    if (kindOn('quiz')) {
      const node = card('Predictions', 'Open the Final winner prediction once the finalists are known and before they pitch. Finalist teams cannot answer it.');
      const about = new Set(openRuns().filter(run => run.snapshot.prediction).map(run => run.snapshot.prediction.about));
      node.append(button('Predict the Final winner', () => { if (confirm('Open the Final winner prediction now?')) command('open_prediction', {about:'final'}); }, {disabled:about.has('final')}),
        button('Predict the top scenario', () => { if (confirm('Open the top scenario prediction now?')) command('open_prediction', {about:'scenario'}); }, {disabled:about.has('scenario')})); side.append(node);
    }
    if (kindOn('poll')) {
      const open = openRuns().some(run => run.snapshot.peoples_choice), node = card('People’s Choice', 'One vote for the finalist teams, after they pitch. Finalists cannot vote.');
      node.append(button(open ? 'People’s Choice is open' : 'Open People’s Choice', () => { if (confirm('Open People’s Choice for participants now?')) command('open_peoples_choice', {}); }, {disabled:open})); side.append(node);
    }
  }

  /* ---------- Audience questions ---------- */
  function drawQa() {
    const node = card('Questions from the audience', 'New questions stay private until you approve them.', 'eng-qa'), settings = state.qa_settings || {};
    const set = values => command('configure_questions', {participants:!!settings.participants, guests:!!settings.guests, ...values});
    node.append(toggle('Participants can ask', settings.participants, value => set({participants:value})), toggle('Guests can ask', settings.guests, value => set({guests:value})));
    const list = element('div', null, 'eng-stack'); list.dataset.qaList = '';
    if ((state.qa || []).length) {
      const tools = element('div', null, 'eng-row');
      const status = select('qa-filter', [['pending','To review'],['approved','Approved'],['answered','Answered'],['merged','Combined'],['rejected','Removed'],['all','All questions']], qaFilter, value => { qaFilter = value; drawQuestions(list); });
      const search = element('input'); search.type = 'search'; search.name = 'qa-search'; search.placeholder = 'Search'; search.value = qaSearch; search.setAttribute('aria-label', 'Search audience questions');
      status.setAttribute('aria-label', 'Which questions to show'); search.addEventListener('input', () => { qaSearch = search.value; drawQuestions(list); });
      tools.append(status, search); node.append(tools);
    }
    node.append(list); drawQuestions(list); return node;
  }
  function drawQuestions(list) {
    list.replaceChildren(); const search = qaSearch.trim().toLocaleLowerCase();
    const items = (state.qa || []).filter(item => (qaFilter === 'all' || item.status === qaFilter) && (!search || item.text.toLocaleLowerCase().includes(search)));
    if (!items.length) list.append(element('p', state.qa?.length ? 'No questions here.' : 'No audience questions yet.', 'eng-hint'));
    items.slice().sort((a, b) => (b.votes || 0) - (a.votes || 0)).forEach(question => {
      const node = element('article', null, 'eng-question'), actions = element('div', null, 'eng-actions'), decide = (decision, extra = {}) => command('moderate_question', {id:question.id, decision, ...extra});
      node.append(element('p', question.text), element('small', `${question.audience === 'guest' ? 'Guest' : 'Participant'} · ${question.votes || 0} ${question.votes === 1 ? 'vote' : 'votes'}`));
      if (question.answer) node.append(element('p', question.answer, 'eng-evidence'));
      if (question.status === 'pending') {
        actions.append(button('Approve question', () => decide('approve'), {compact:true, style:'primary'}));
        const targets = (state.qa || []).filter(item => item.id !== question.id && ['approved', 'answered'].includes(item.status));
        if (targets.length) {
          const box = element('details'), choice = select('merge-target', [['', 'Choose a published question'], ...targets.map(item => [item.id, item.text])], '', () => {});
          choice.setAttribute('aria-label', 'Combine with a published question'); box.dataset.keep = 'merge-' + question.id;
          box.append(element('summary', 'Already asked?'), choice, button('Combine questions', () => {
            if (!choice.value) { notify('Choose a published question first.'); return; }
            command('merge_question', {id:question.id, target_id:choice.value});
          }, {compact:true})); node.append(box);
        }
      }
      if (question.status === 'merged') actions.append(button('Restore for review', () => decide('restore'), {compact:true}));
      if (question.status === 'approved') {
        const answer = element('textarea'); answer.name = 'answer'; answer.rows = 2; answer.maxLength = 1000; answer.value = answerDrafts[question.id] || '';
        answer.placeholder = 'Write an answer to share'; answer.setAttribute('aria-label', 'Public answer');
        answer.addEventListener('input', () => { answerDrafts[question.id] = answer.value; }); node.append(answer);
        actions.append(button('Publish answer', () => {
          if (!answer.value.trim()) { notify('Write an answer first.'); return; }
          command('moderate_question', {id:question.id, decision:'answer', answer:answer.value.trim()}, () => { delete answerDrafts[question.id]; });
        }, {compact:true}));
      }
      if (['pending', 'approved', 'answered'].includes(question.status)) actions.append(button('Remove', () => { if (question.status === 'pending' || confirm('Remove this question from the audience?')) decide('reject'); }, {compact:true}));
      node.append(actions); list.append(node);
    });
  }

  /* ---------- Results ---------- */
  function download(file, run) {
    if (!window.EM?.download) { notify('Downloads are unavailable in this session.'); return; }
    window.EM.download(`${path}/${file}?run_id=${encodeURIComponent(run.id)}`).catch(error => notify(error?.message || 'Could not download the results.'));
  }
  function questionResults(target, run) {
    (run.question_analytics || []).forEach(metrics => {
      const question = run.snapshot.questions.find(item => item.id === metrics.question_id); if (!question) return;
      const box = element('div', null, 'eng-result'); box.append(element('h4', question.prompt));
      if (choicesOf(question).length && metrics.distribution) box.append(resultBars(question, metrics, metrics.correct_count != null));
      box.append(element('p', metricsText(metrics), 'eng-hint')); target.append(box);
    });
  }
  function drawResults() {
    const view = element('div', null, 'eng-stack'); if (kindOn('quiz') || (state.leaderboard || []).length) view.append(drawLeaderboard());
    const rated = (state.session_ratings || []); if (rated.length) {
      const node = card('Session ratings', 'Averages appear once five people have answered.'), names = new Map((state.sessions || []).map(item => [item.id, item]));
      rated.forEach(rating => { const session = names.get(rating.agenda_item_id), row = element('div', null, 'eng-line');
        row.append(element('span', session ? `${session.time ? session.time + ' · ' : ''}${session.title}` : 'Earlier session'), element('b', rating.average == null ? `${rating.respondents} ${rating.respondents === 1 ? 'rating' : 'ratings'}` : `${rating.average} of 5 · ${rating.respondents} ratings`)); node.append(row); });
      view.append(node);
    }
    const done = (state.runs || []).filter(run => run.status === 'completed').reverse(), node = card('Finished activities');
    if (!done.length) node.append(element('p', 'Results appear here when you finish an activity.', 'eng-hint'));
    done.forEach(run => {
      const paced = run.snapshot.kind === 'survey' || run.test, item = element('details', null, 'eng-finished'), summary = element('summary'), words = element('span', null, 'eng-item-text'); item.dataset.keep = 'done-' + run.id;
      const when = run.completed_at ? new Date(run.completed_at * 1000).toLocaleString([], {day:'numeric', month:'short', hour:'2-digit', minute:'2-digit'}) : '';
      words.append(element('strong', run.snapshot.title), element('small', [TEST_NAMES[run.test] || KINDS[run.snapshot.kind] || 'Poll', paced ? `${run.respondents || 0} people` : countText((run.question_analytics || []).length) + ' asked', when].filter(Boolean).join(' · ')));
      summary.append(tile(run.snapshot.kind || 'poll'), words); item.append(summary); questionResults(item, run);
      if (!run.test) item.append(button(paced ? 'Download answers' : 'Download results', () => download(paced ? 'survey.csv' : 'analytics.csv', run), {compact:true}));
      node.append(item);
    });
    view.append(node);
    if (document.getElementById('nav')?.querySelector('[data-t="quiz"]')) {
      const older = card('Earlier screens', 'Results from the previous Quiz and Audience questions screens stay there. Those screens no longer send questions.'), actions = element('div', null, 'eng-actions');
      actions.append(button('Earlier quiz results', () => { location.hash = '#quiz'; }), button('Earlier audience questions', () => { location.hash = '#audience'; })); older.append(actions); view.append(older);
    }
    return view;
  }
  function drawLeaderboard() {
    const node = card('Quiz leaderboard', 'Points from answers already shown. Guests are not ranked. The hall shows the top five as first name and last initial.'), rows = state.leaderboard || [];
    if (!rows.length) node.append(element('p', 'No one has answered a quiz question yet.'));
    else {
      const table = element('table', null, 'eng-leaderboard'), head = element('tr'), body = element('tbody'), top = element('thead'); ['Rank', 'Name', 'Points'].forEach(label => { const cell = element('th', label); cell.scope = 'col'; head.append(cell); }); top.append(head);
      rows.forEach((row, index) => { const line = element('tr'); line.hidden = index >= 10; line.append(element('td', String(row.rank)), element('td', row.label || row.name), element('td', `${row.earned} of ${row.available}`)); body.append(line); });
      table.append(top, body); node.append(table);
      if (rows.length > 10) node.append(button(`Show all ${rows.length}`, event => { body.querySelectorAll('tr').forEach(line => { line.hidden = false; }); event.currentTarget.remove(); }, {compact:true}));
    }
    (state.learning || []).forEach(item => node.append(element('p', item.before == null ? `${item.title}: ${item.matched} answered both the warm-up and the post-test. Shown from ${item.suppressed_below}.`
      : `${item.title}: ${item.before}% correct in the warm-up, ${item.after}% in the post-test (${item.matched} people answered both).`)));
    const shown = state.board?.kind, actions = element('div', null, 'eng-actions'), scored = rows.some(row => row.earned > 0);
    if (shown) node.append(element('p', shown === 'champion' ? 'The hall shows the champion.' : 'The hall shows the standings.', 'eng-hint'));
    actions.append(button('Show standings on the hall', () => command('share_leaderboard', {show:'standings'}), {glyph:'screen', disabled:!scored}),
      button('Announce champion', async () => {
        const choice = await ask({title:'Announce the champion', text:'Shows the winner on the hall screen now.', confirm:'Announce', build:values => {
          values.prize = ''; const prize = element('input'); prize.type = 'text'; prize.maxLength = 200; prize.addEventListener('input', () => { values.prize = prize.value; }); return field('Prize (optional)', prize); }});
        if (choice && root) command('share_leaderboard', {show:'champion', ...(choice.prize.trim() ? {prize:choice.prize.trim()} : {})});
      }, {disabled:!scored}));
    if (shown) actions.append(button('Hide from the hall', () => command('share_leaderboard', {show:'off'}))); node.append(actions); return node;
  }

  /* Countdown display; the server owns every deadline. */
  function tick() {
    if (!root || !state) return;
    if (!root.isConnected) { clear(); return; }
    let due = '';
    root.querySelectorAll('[data-until]').forEach(node => {
      const left = Math.max(0, Number(node.dataset.until) - now());
      if (!left) due += node.dataset.until + ';';
      if (node.classList.contains('eng-ring')) { node.querySelector('b').textContent = String(Math.ceil(left)); node.style.setProperty('--left', String(Math.min(1, left / Number(node.dataset.total)))); node.classList.toggle('eng-last', left <= 5); }
      else node.textContent = `${node.dataset.label} ${left >= 60 ? duration(Math.ceil(left)) : Math.ceil(left) + ' s'}`;
    });
    if (due && due !== crossed) { crossed = due; refresh(); }
  }
  async function mount(target, reader, writer, options = {}) {
    if (root === target && state) return refresh();
    clear(); root = target; read = reader; write = writer; capabilities = options; const stamp = generation;
    root.replaceChildren(element('p', 'Loading…'));
    try { const result = await reader(path); if (stamp === generation) { accept(result); build(); redraw(true); } }
    catch (error) { if (stamp === generation) root.replaceChildren(element('p', error?.message || 'Engagement is unavailable.')); }
  }
  window.EngagementDesk = {mount, clear, canLeave};
})();
