/* Question editor for the Engagement area. It works on a plain draft object and
   hands the finished payload back; it never talks to the server itself. */
(function () {
  'use strict';
  const PATHS = {
    single: 'M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18zM12 14a2 2 0 1 0 0-4 2 2 0 0 0 0 4z',
    multi: 'M5 4h14a1 1 0 0 1 1 1v14a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V5a1 1 0 0 1 1-1zM8 12l3 3 5-6',
    true_false: 'M3 12l4 4 6-8M15 9l6 6M21 9l-6 6',
    rating: 'M12 3l2.6 5.3 5.9.9-4.3 4.1 1 5.8L12 16.3 6.8 19l1-5.8L3.5 9.2l5.9-.9z',
    nps: 'M4 18V12M9 18V9M14 18V6M19 18V3', text: 'M4 6h16M4 12h16M4 18h9',
    quiz: 'M8 4h8v5a4 4 0 0 1-8 0zM8 6H4a3 3 0 0 0 4 4M16 6h4a3 3 0 0 1-4 4M12 13v4M8 21h8M9 17h6',
    poll: 'M4 20V13h4v7M10 20V4h4v16M16 20V9h4v11', survey: 'M6 3h12v18H6zM9 8h6M9 12h6M9 16h3',
    check: 'M5 12l5 5 9-11', up: 'M12 19V5M6 11l6-6 6 6', down: 'M12 5v14M6 13l6 6 6-6',
    copy: 'M9 9h11v11H9zM5 15H4V4h11v1', trash: 'M4 7h16M9 7V4h6v3M6 7l1 13h10l1-13', plus: 'M12 5v14M5 12h14',
    close: 'M6 6l12 12M18 6L6 18', back: 'M15 5l-7 7 7 7', gear: 'M4 7h10M18 7h2M4 17h4M12 17h8M14 5v4M8 15v4',
    play: 'M7 4l13 8-13 8z', pause: 'M8 5v14M16 5v14', clock: 'M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18zM12 7v5l3 2',
    next: 'M5 5l9 7-9 7zM19 5v14', import: 'M12 3v12M7 10l5 5 5-5M4 20h16', spark: 'M12 3l1.8 5.2L19 10l-5.2 1.8L12 17l-1.8-5.2L5 10l5.2-1.8zM19 16v4M17 18h4',
    screen: 'M3 5h18v12H3zM8 21h8M12 17v4', people: 'M9 11a3 3 0 1 0 0-6 3 3 0 0 0 0 6zM3 20c0-3 2.7-5 6-5s6 2 6 5M16 5a3 3 0 0 1 0 6M17 15c2.4.4 4 2 4 5',
    warn: 'M12 4l9 16H3zM12 10v4M12 17h.01'
  };
  const KINDS = {quiz:'Quiz', poll:'Poll', survey:'Survey'};
  const TYPES = [['single','One answer'],['multi','Several answers'],['true_false','True or false'],['rating','Rating 1–5'],['nps','Score 0–10'],['text','Written answer']];
  const TYPE_NAMES = Object.fromEntries(TYPES);
  const PLAN = {mode:'manual', seconds:20, reveal:false, pause:8};
  const TIMES = [10, 15, 20, 30, 45, 60, 90, 120];
  let serial = 0;

  function element(tag, value, className) {
    const node = document.createElement(tag);
    if (value != null) node.textContent = value;
    if (className) node.className = className;
    return node;
  }
  function icon(name, size = 18) {
    const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg'), path = document.createElementNS('http://www.w3.org/2000/svg', 'path');
    for (const [key, value] of Object.entries({viewBox:'0 0 24 24', width:size, height:size, fill:'none', stroke:'currentColor',
      'stroke-width':2, 'stroke-linecap':'round', 'stroke-linejoin':'round', 'aria-hidden':'true', focusable:'false'})) svg.setAttribute(key, value);
    path.setAttribute('d', PATHS[name] || PATHS.text); svg.append(path); return svg;
  }
  function button(label, action, {style = 'ghost', glyph, disabled = false, compact = false} = {}) {
    const node = element('button', null, 'btn' + (style === 'primary' ? '' : ' ' + style) + (compact ? ' sm' : ''));
    node.type = 'button'; node.disabled = disabled;
    if (glyph) node.append(icon(glyph, 16));
    node.append(document.createTextNode(label));
    node.addEventListener('click', action); return node;
  }
  function iconButton(label, glyph, action, disabled = false) {
    const node = element('button', null, 'eng-icon-button'); node.type = 'button'; node.disabled = disabled;
    node.setAttribute('aria-label', label); node.title = label; node.append(icon(glyph, 17));
    node.addEventListener('click', action); return node;
  }
  function tile(kind) { const node = element('span', null, 'eng-tile eng-' + kind); node.append(icon(kind)); return node; }
  function field(label, control, hint) {
    const wrap = element('label', null, 'eng-field'); wrap.append(element('span', label, 'eng-label'), control);
    if (hint) wrap.append(element('small', hint)); return wrap;
  }
  /* One choice out of a few, as a segmented control built on real radio buttons. */
  function segments(label, items, value, change, className = '') {
    const group = element('div', null, 'eng-segments ' + className), name = 'eng-seg-' + (++serial);
    group.setAttribute('role', 'radiogroup'); group.setAttribute('aria-label', label);
    for (const [key, title, glyph] of items) {
      const wrap = element('label'), input = element('input'); input.type = 'radio'; input.name = name; input.value = key; input.checked = key === value;
      input.addEventListener('change', () => { if (input.checked) change(key); });
      const face = element('span'); if (glyph) face.append(icon(glyph, 17)); face.append(document.createTextNode(title));
      wrap.append(input, face); group.append(wrap);
    }
    return group;
  }
  function toggle(label, checked, change, hint) {
    const wrap = element('label', null, 'eng-toggle'), input = element('input'), text = element('span', label);
    input.type = 'checkbox'; input.setAttribute('role', 'switch'); input.checked = !!checked;
    input.addEventListener('change', () => change(input.checked, input));
    if (hint) text.append(element('small', hint));
    wrap.append(text, input); return wrap;
  }
  function select(name, items, value, change) {
    const node = element('select'); node.name = name;
    for (const [key, title] of items) { const option = element('option', title); option.value = key; node.append(option); }
    node.value = value; node.addEventListener('change', () => change(node.value)); return node;
  }
  function duration(seconds) {
    if (seconds < 60) return `${seconds} s`;
    const minutes = Math.floor(seconds / 60), rest = seconds % 60;
    return rest ? `${minutes} min ${rest} s` : `${minutes} min`;
  }
  function timeItems(current, first) {
    const times = current && !TIMES.includes(current) ? [...TIMES, current].sort((a, b) => a - b) : TIMES;
    return [...first, ...times.map(value => [String(value), duration(value)])];
  }
  const planOf = activity => ({...PLAN, ...(activity.plan || {})});
  /* How long a live round takes when nobody waits. */
  function roundSeconds(activity) {
    const plan = planOf(activity);
    return activity.questions.reduce((sum, item) => sum + (item.seconds || plan.seconds || 30) + plan.pause, 0);
  }
  function choicesOf(question) {
    return question.type === 'true_false' ? ['True', 'False'] : question.type === 'rating' ? ['1', '2', '3', '4', '5']
      : question.type === 'nps' ? [...Array(11).keys()].map(String) : ['single', 'multi'].includes(question.type) ? question.options || [] : [];
  }

  /* Problems that stop a save ("error") and advice that does not ("tip"). */
  function review(question, activity) {
    const found = [], add = (level, text) => found.push({level, text});
    const options = (question.options || []).map(value => value.trim());
    const filled = options.filter(Boolean);
    if (!question.prompt.trim()) add('error', 'Write the question.');
    if (question.prompt.length > 500) add('error', 'Shorten the question to 500 characters.');
    if (['single', 'multi'].includes(question.type)) {
      if (filled.length < 2) add('error', 'Add at least two answers.');
      if (new Set(filled.map(value => value.toLocaleLowerCase())).size < filled.length) add('error', 'Two answers are the same.');
      if (filled.some(value => value.length > 150)) add('error', 'Shorten answers to 150 characters.');
      else if (filled.some(value => value.length > 70)) add('tip', 'A long answer wraps over several lines on a phone.');
    }
    if (activity.kind === 'quiz') {
      const correct = question.correct.filter(index => question.type === 'true_false' || options[index]);
      if (!correct.length) add('error', question.type === 'multi' ? 'Tick every correct answer.' : 'Tick the correct answer.');
    }
    const seconds = question.seconds || planOf(activity).seconds;
    if (activity.kind !== 'survey' && seconds && question.prompt.trim()) {
      const words = [question.prompt, ...(question.type === 'true_false' ? [] : filled)].join(' ').split(/\s+/).filter(Boolean).length;
      const reading = Math.ceil(words / 3) + 3;
      if (reading > seconds) add('tip', `This takes about ${reading} s to read and answer, but closes after ${seconds} s.`);
    }
    return found;
  }

  function blank(kind) {
    return {key:++serial, type:kind === 'survey' ? 'rating' : 'single', prompt:'', options:['', ''], correct:[], points:1, explanation:'', required:false, seconds:null, evidence:''};
  }
  function load(item, kind) {
    return {...blank(kind), ...item, key:++serial, options:['single', 'multi'].includes(item.type) ? [...(item.options || [])] : ['', ''],
      correct:[...(item.correct || [])], explanation:item.explanation || '', evidence:item.evidence || '', seconds:item.seconds || null, points:item.points || 1};
  }

  function mount(target, options) {
    const source = options.draft || {kind:'quiz'};
    const draft = {id:source.id, title:source.title || '', description:source.description || '', kind:source.kind, agenda_item_id:source.agenda_item_id,
      audiences:[...(source.audiences || ['participant'])], plan:planOf(source), questions:(source.questions || []).map(item => load(item, source.kind))};
    if (!draft.questions.length) draft.questions.push(blank(draft.kind));
    let selected = draft.questions[0].key, dirty = !!options.unsaved, answerShown = false, checked = false;
    const shell = element('form', null, 'eng-editor'); shell.noValidate = true;
    const head = element('header', null, 'eng-editor-head'), title = element('input', null, 'eng-title');
    title.name = 'title'; title.value = draft.title; title.maxLength = 120; title.setAttribute('aria-label', 'Title');
    title.placeholder = `Name this ${KINDS[draft.kind].toLowerCase()}`;
    title.addEventListener('input', () => { draft.title = title.value; touched(); });
    const saved = element('span', '', 'eng-saved');
    const list = element('nav', null, 'eng-question-list'); list.setAttribute('aria-label', 'Questions');
    const pane = element('section', null, 'eng-question-pane'), preview = element('aside', null, 'eng-preview');
    preview.setAttribute('aria-label', 'Phone preview');
    const save = element('button', 'Save draft', 'btn ghost'); save.type = 'submit';
    head.append(iconButton('All activities', 'back', () => options.close()), title, saved, save,
      button('Save and make ready', () => submit(true), {style:'primary'}));
    const body = element('div', null, 'eng-editor-body'); body.append(list, pane, preview);
    shell.append(head, body); target.replaceChildren(shell);
    shell.addEventListener('submit', event => { event.preventDefault(); submit(false); });
    shell.addEventListener('keydown', event => {
      if (!(event.metaKey || event.ctrlKey)) return;
      if (event.key.toLowerCase() === 's') { event.preventDefault(); submit(false); }
      if (event.key.toLowerCase() === 'd' && current()) { event.preventDefault(); duplicate(); }
    });
    const current = () => draft.questions.find(item => item.key === selected);
    function status() { saved.textContent = dirty ? 'Unsaved changes' : draft.id ? 'Saved' : ''; }
    function touched() { dirty = true; status(); drawList(); drawChecks(); drawPreview(); }
    function redraw(focus) {
      drawList(); drawPane(); drawPreview(); status();
      if (focus) pane.querySelector(focus)?.focus();
    }
    function show(key, focus) { selected = key; answerShown = false; redraw(focus); }

    function drawList() {
      const focused = list.contains(document.activeElement) ? document.activeElement.dataset.key : null;
      list.replaceChildren();
      const settings = element('button', null, 'eng-list-item'); settings.type = 'button'; settings.dataset.key = 'settings';
      const plan = draft.plan, about = draft.kind === 'survey' ? 'Everyone answers at their own pace'
        : `${plan.mode === 'autopilot' ? 'Autopilot' : 'You send'} · ${plan.seconds ? duration(plan.seconds) + ' each' : 'no time limit'}`;
      const words = element('span'); words.append(element('strong', 'Timing and audience'), element('small', about));
      settings.append(icon('gear'), words); settings.setAttribute('aria-current', String(selected === 'settings'));
      settings.addEventListener('click', () => show('settings')); list.append(settings);
      draft.questions.forEach((question, index) => {
        const row = element('button', null, 'eng-list-item'); row.type = 'button'; row.dataset.key = String(question.key);
        const text = element('span'); text.append(element('strong', question.prompt.trim() || 'New question'),
          element('small', TYPE_NAMES[question.type] + (draft.kind === 'quiz' ? ` · ${question.points} ${question.points === 1 ? 'point' : 'points'}` : '')));
        row.append(element('b', String(index + 1)), text); row.setAttribute('aria-current', String(question.key === selected));
        if (checked && review(question, draft).some(item => item.level === 'error')) { const mark = element('i', null, 'eng-warn'); mark.append(icon('warn', 16)); mark.title = 'Needs attention'; row.append(mark); }
        row.addEventListener('click', () => show(question.key)); list.append(row);
      });
      const tools = element('div', null, 'eng-list-tools');
      tools.append(button('Add question', () => add(), {glyph:'plus', disabled:draft.questions.length >= 100}));
      if (options.importer) tools.append(button('Import', () => options.importer(draft.kind, insert), {glyph:'import'}));
      list.append(tools);
      if (draft.kind !== 'survey') list.append(element('p', `About ${duration(Math.round(roundSeconds(draft) / 5) * 5)} for the whole round.`, 'eng-hint'));
      if (focused) [...list.querySelectorAll('[data-key]')].find(item => item.dataset.key === focused)?.focus();
    }
    function add() { const item = blank(draft.kind); draft.questions.push(item); dirty = true; show(item.key, '[name=prompt]'); }
    function insert(items) {
      const room = 100 - (draft.questions.length === 1 && !draft.questions[0].prompt.trim() && !draft.questions[0].id ? 0 : draft.questions.length);
      const fresh = items.slice(0, room).map(item => load(item, draft.kind));
      if (fresh.length < items.length) options.notify(`An activity holds up to 100 questions. ${fresh.length} of ${items.length} were added.`);
      if (!fresh.length) return;
      const only = draft.questions.length === 1 && !draft.questions[0].prompt.trim() && !draft.questions[0].id;
      draft.questions = [...(only ? [] : draft.questions), ...fresh];
      dirty = true; show(fresh[0].key);
    }
    function duplicate() {
      const index = draft.questions.findIndex(item => item.key === selected), copy = load(structuredCopy(draft.questions[index]), draft.kind);
      delete copy.id; draft.questions.splice(index + 1, 0, copy); dirty = true; show(copy.key, '[name=prompt]');
    }
    function move(step) {
      const index = draft.questions.findIndex(item => item.key === selected), [item] = draft.questions.splice(index, 1);
      draft.questions.splice(index + step, 0, item); dirty = true; redraw();
    }
    function remove() {
      const question = current(), index = draft.questions.indexOf(question);
      if ((question.id || question.prompt.trim() || question.options.some(value => value.trim())) && !confirm('Remove this question?')) return;
      draft.questions.splice(index, 1); if (!draft.questions.length) draft.questions.push(blank(draft.kind));
      dirty = true; show(draft.questions[Math.min(index, draft.questions.length - 1)].key);
    }

    function drawPane() {
      pane.replaceChildren();
      if (selected === 'settings') { drawSettings(); return; }
      const question = current(), index = draft.questions.indexOf(question);
      const bar = element('div', null, 'eng-pane-bar');
      bar.append(element('h3', `Question ${index + 1} of ${draft.questions.length}`),
        iconButton('Move earlier', 'up', () => move(-1), index === 0), iconButton('Move later', 'down', () => move(1), index === draft.questions.length - 1),
        iconButton('Duplicate question', 'copy', duplicate), iconButton('Remove question', 'trash', remove));
      const types = TYPES.filter(([key]) => draft.kind !== 'quiz' || ['single', 'multi', 'true_false'].includes(key));
      const prompt = element('textarea', null, 'eng-prompt'); prompt.name = 'prompt'; prompt.rows = 2; prompt.maxLength = 500; prompt.value = question.prompt;
      prompt.placeholder = 'Type your question'; prompt.setAttribute('aria-label', 'Question');
      prompt.addEventListener('input', () => { question.prompt = prompt.value; touched(); });
      pane.append(bar, prompt, segments('Answer type', types.map(([key, name]) => [key, name, key]), question.type, value => {
        question.type = value;
        if (value === 'true_false') question.correct = question.correct.filter(item => item < 2);
        if (value !== 'multi') question.correct = question.correct.slice(0, 1);
        if (['single', 'multi'].includes(value) && question.options.length < 2) question.options = ['', ''];
        dirty = true; redraw(`[value=${value}]`);
      }, 'eng-types'));
      if (['single', 'multi', 'true_false'].includes(question.type)) pane.append(drawOptions(question));
      const extras = element('div', null, 'eng-row');
      if (draft.kind === 'quiz') {
        const points = element('input'); points.type = 'number'; points.name = 'points'; points.min = '1'; points.max = '100'; points.value = String(question.points);
        points.addEventListener('input', () => { question.points = Number(points.value); touched(); });
        extras.append(field('Points', points));
      }
      if (draft.kind !== 'survey') extras.append(field('Time to answer', select('seconds',
        timeItems(question.seconds, [['', draft.plan.seconds ? `Same as the rest (${duration(draft.plan.seconds)})` : 'Same as the rest (no limit)']]),
        question.seconds ? String(question.seconds) : '', value => { question.seconds = value ? Number(value) : null; touched(); })));
      if (draft.kind === 'survey') extras.append(toggle('Must be answered', question.required, value => { question.required = value; touched(); }));
      pane.append(extras);
      if (draft.kind !== 'survey') {
        const explanation = element('textarea'); explanation.name = 'explanation'; explanation.rows = 2; explanation.maxLength = 1000; explanation.value = question.explanation;
        explanation.addEventListener('input', () => { question.explanation = explanation.value; touched(); });
        pane.append(field('Explanation (optional)', explanation, 'Attendees see this with the revealed answer.'));
      }
      if (question.evidence) {
        const quote = element('blockquote', question.evidence, 'eng-evidence'); pane.append(element('p', 'From your text', 'eng-label'), quote);
      }
      const checks = element('ul', null, 'eng-checks'); checks.setAttribute('aria-live', 'polite'); pane.append(checks); drawChecks();
    }
    function drawChecks() {
      const target = pane.querySelector('.eng-checks'); if (!target || !current()) return;
      const items = review(current(), draft).filter(item => item.level === 'tip' || checked);
      target.replaceChildren(...items.map(item => { const row = element('li', null, 'eng-' + item.level); row.append(icon('warn', 16), document.createTextNode(item.text)); return row; }));
    }
    function drawOptions(question) {
      const fixed = question.type === 'true_false', labels = fixed ? ['True', 'False'] : question.options;
      const group = element('div', null, 'eng-options'); group.setAttribute('role', 'group'); group.setAttribute('aria-label', 'Answers');
      if (draft.kind === 'quiz') group.append(element('p', question.type === 'multi' ? 'Tick every correct answer.' : 'Tick the correct answer.', 'eng-hint'));
      labels.forEach((value, index) => {
        const row = element('div', null, 'eng-option');
        if (draft.kind === 'quiz') {
          const mark = element('input'); mark.type = question.type === 'multi' ? 'checkbox' : 'radio'; mark.name = 'correct'; mark.checked = question.correct.includes(index);
          mark.setAttribute('aria-label', `Answer ${index + 1} is correct`);
          mark.addEventListener('change', () => {
            question.correct = question.type === 'multi' ? (mark.checked ? [...question.correct, index] : question.correct.filter(item => item !== index)).sort() : [index];
            group.querySelectorAll('.eng-option').forEach((item, at) => item.classList.toggle('eng-correct', question.correct.includes(at))); touched();
          });
          row.classList.toggle('eng-correct', mark.checked); row.append(mark);
        } else row.append(element('b', String.fromCharCode(65 + index)));
        const input = element('input'); input.type = 'text'; input.name = 'option'; input.value = value; input.maxLength = 150; input.readOnly = fixed;
        input.placeholder = `Answer ${index + 1}`; input.setAttribute('aria-label', `Answer ${index + 1}`);
        input.addEventListener('input', () => { question.options[index] = input.value; touched(); });
        input.addEventListener('paste', event => {
          const lines = (event.clipboardData?.getData('text') || '').split(/\r?\n/).map(line => line.trim()).filter(Boolean);
          if (fixed || lines.length < 2) return;
          event.preventDefault(); question.options.splice(index, 1, ...lines.map(line => line.slice(0, 150)));
          question.options = question.options.filter((item, at) => item.trim() || at < 2).slice(0, 8); question.correct = []; dirty = true; redraw();
        });
        input.addEventListener('keydown', event => {
          if (event.key !== 'Enter') return;
          event.preventDefault(); const next = index + 1;
          if (next === question.options.length && !fixed && next < 8) { question.options.push(''); dirty = true; redraw(); }
          pane.querySelectorAll('[name=option]')[next]?.focus();
        });
        row.append(input);
        if (!fixed) row.append(iconButton(`Remove answer ${index + 1}`, 'close', () => {
          question.options.splice(index, 1);
          question.correct = question.correct.filter(item => item !== index).map(item => item > index ? item - 1 : item); dirty = true; redraw();
        }, question.options.length <= 2));
        group.append(row);
      });
      if (!fixed && question.options.length < 8) group.append(button('Add answer', () => {
        question.options.push(''); dirty = true; redraw(); [...pane.querySelectorAll('[name=option]')].pop().focus();
      }, {glyph:'plus', compact:true}));
      return group;
    }
    function drawSettings() {
      pane.append(element('h3', 'Timing and audience'));
      if (options.kinds.length > 1 && !draft.agenda_item_id) pane.append(element('p', 'What is it?', 'eng-label'), segments('Activity type', options.kinds.map(kind => [kind, KINDS[kind], kind]), draft.kind, value => {
        draft.kind = value;
        draft.questions.forEach(item => {
          if (value === 'quiz' && !['single', 'multi', 'true_false'].includes(item.type)) item.type = 'single';
        });
        title.placeholder = `Name this ${KINDS[value].toLowerCase()}`; dirty = true; redraw(`[value=${value}]`);
      }));
      pane.append(element('p', {quiz:'Scored questions with a correct answer. Points count on the leaderboard.', poll:'Ask for opinions and show the result. No points.',
        survey:'Everyone answers all questions at their own pace. No points.'}[draft.kind], 'eng-hint'));
      if (draft.kind !== 'survey') {
        const plan = draft.plan, change = values => { Object.assign(plan, values); dirty = true; redraw(); };
        pane.append(element('p', 'Who sends the questions?', 'eng-label'), segments('Sending', [['manual', 'I send each one', 'play'], ['autopilot', 'Autopilot', 'clock']], plan.mode,
          value => { change(value === 'autopilot' ? {mode:value, seconds:plan.seconds || 20} : {mode:value}); pane.querySelector(`[value=${value}]`)?.focus(); }));
        pane.append(element('p', plan.mode === 'autopilot'
          ? 'You press Start once, or set a start time. Each question opens, closes and shows its answer by itself. You can pause, skip or take over at any time.'
          : 'Nothing is sent until you press Send. The time below is filled in for you.', 'eng-hint'));
        const row = element('div', null, 'eng-row');
        row.append(field('Time for each question', select('plan-seconds', timeItems(plan.seconds, plan.mode === 'manual' ? [['', 'No time limit']] : []),
          plan.seconds ? String(plan.seconds) : '', value => change(value ? {seconds:Number(value)} : {seconds:null, reveal:false}))));
        if (plan.mode === 'autopilot') row.append(field('Show each answer for', select('plan-pause', [5, 8, 12, 20, 30, ...([5, 8, 12, 20, 30].includes(plan.pause) ? [] : [plan.pause])].map(value => [String(value), duration(value)]),
          String(plan.pause), value => change({pause:Number(value)}))));
        pane.append(row);
        if (plan.mode === 'manual' && plan.seconds) pane.append(toggle(draft.kind === 'quiz' ? 'Show the answer when time ends' : 'Show the result when time ends', plan.reveal, value => change({reveal:value})));
      }
      const audience = (name, label, hint) => toggle(label, draft.audiences.includes(name), (value, input) => {
        const next = value ? [...draft.audiences, name] : draft.audiences.filter(item => item !== name);
        if (!next.length) { input.checked = true; return; }
        draft.audiences = next; touched();
      }, hint);
      pane.append(element('p', 'Who can take part?', 'eng-label'), audience('participant', 'Participants'),
        audience('guest', 'Guests', draft.kind === 'quiz' ? 'Guests can play but are not ranked.' : 'Guests answer without giving a name.'));
      const about = element('textarea'); about.name = 'description'; about.rows = 2; about.maxLength = 500; about.value = draft.description;
      about.addEventListener('input', () => { draft.description = about.value; touched(); });
      pane.append(field('Description (optional)', about));
    }
    function drawPreview() {
      preview.replaceChildren();
      const question = current() || draft.questions[0], reveal = answerShown && draft.kind === 'quiz';
      if (draft.kind === 'quiz') preview.append(segments('Preview', [['question', 'Question'], ['answer', 'Answer']], answerShown ? 'answer' : 'question', value => { answerShown = value === 'answer'; drawPreview(); }));
      const phone = element('div', null, 'eng-phone');
      const meta = element('div', null, 'eng-phone-meta'), seconds = question.seconds || draft.plan.seconds;
      meta.append(element('span', `Question ${draft.questions.indexOf(question) + 1} of ${draft.questions.length}`));
      if (draft.kind !== 'survey' && seconds && !reveal) meta.append(element('span', duration(seconds)));
      phone.append(meta, element('p', question.prompt.trim() || 'Your question appears here.', 'eng-phone-prompt'));
      if (question.type === 'text') phone.append(element('div', 'Write an answer', 'eng-phone-text'));
      else {
        const scale = ['rating', 'nps'].includes(question.type), answers = element('div', null, scale ? 'eng-phone-scale' : 'eng-phone-answers');
        choicesOf(question).forEach((value, index) => {
          const row = element('div', value.trim() || `Answer ${index + 1}`); if (!value.trim()) row.classList.add('eng-empty');
          if (reveal && question.correct.includes(index)) { row.classList.add('eng-right'); row.append(icon('check', 16)); }
          answers.append(row);
        });
        phone.append(answers);
      }
      if (reveal && question.explanation.trim()) phone.append(element('p', question.explanation, 'eng-phone-why'));
      if (!reveal) phone.append(element('div', 'Submit answer', 'eng-phone-submit'));
      preview.append(phone, element('p', 'Preview only. Nothing is sent.', 'eng-hint'));
    }

    function payload() {
      const quiz = draft.kind === 'quiz', survey = draft.kind === 'survey';
      return {...(draft.id ? {id:draft.id} : {}), title:draft.title.trim(), description:draft.description.trim(), kind:draft.kind, audiences:[...draft.audiences],
        ...(survey ? (draft.agenda_item_id ? {agenda_item_id:draft.agenda_item_id} : {}) : {plan:{...draft.plan}}),
        questions:draft.questions.map(item => {
          const choice = ['single', 'multi'].includes(item.type), kept = item.options.map((value, index) => [value.trim(), index]).filter(([value]) => value);
          return {...(item.id ? {id:item.id} : {}), type:item.type, prompt:item.prompt.trim(), ...(choice ? {options:kept.map(([value]) => value)} : {}),
            ...(quiz ? {points:item.points, correct:choice ? kept.flatMap(([, index], at) => item.correct.includes(index) ? [at] : []) : [...item.correct]} : {}),
            ...(survey ? {required:item.required} : item.seconds ? {seconds:item.seconds} : {}),
            ...(!survey && item.explanation.trim() ? {explanation:item.explanation.trim()} : {}), ...(item.evidence ? {evidence:item.evidence} : {})};
        })};
    }
    const content = () => JSON.stringify(payload(), (key, value) => key === 'id' ? undefined : value);
    async function submit(ready) {
      checked = true;
      if (!draft.title.trim()) { options.notify(`Give this ${KINDS[draft.kind].toLowerCase()} a name.`); drawList(); title.focus(); return false; }
      if (draft.kind === 'quiz' && draft.questions.some(item => !Number.isInteger(item.points) || item.points < 1 || item.points > 100)) {
        show(draft.questions.find(item => !Number.isInteger(item.points) || item.points < 1 || item.points > 100).key, '[name=points]');
        options.notify('Choose 1 to 100 points.'); return false;
      }
      const broken = draft.questions.filter(item => review(item, draft).some(found => found.level === 'error'));
      if (broken.length) {
        if (!broken.includes(current())) show(broken[0].key); else redraw();
        options.notify(broken.length === 1 ? `Question ${draft.questions.indexOf(broken[0]) + 1} needs attention.` : `${broken.length} questions need attention.`); return false;
      }
      const body = payload(), sent = content(), keys = draft.questions.map(item => item.key);
      return options.save(body, ready, stored => {
        // Keep what was typed since; only take over the IDs the server gave.
        draft.id = stored.id;
        stored.questions.forEach((item, index) => { const question = draft.questions.find(entry => entry.key === keys[index]); if (question) question.id = item.id; });
        dirty = content() !== sent; status();
      });
    }
    redraw(); if (!draft.title && !options.unsaved) title.focus();
    return {isDirty:() => dirty, insert};
  }
  const structuredCopy = value => JSON.parse(JSON.stringify(value));

  /* A small question in a dialog. Resolves to the entered values, or null when dismissed. */
  function ask({title, text, build, confirm:label = 'OK', cancel = 'Cancel'}) {
    return new Promise(resolve => {
      const dialog = element('dialog', null, 'eng-dialog'), form = element('form'), values = {};
      const heading = element('h2', title); heading.id = 'eng-dialog-' + (++serial); dialog.setAttribute('aria-labelledby', heading.id);
      form.append(heading); if (text) form.append(element('p', text));
      if (build) form.append(build(values));
      const actions = element('div', null, 'eng-dialog-actions'), go = element('button', label, 'btn'); go.type = 'submit';
      let result = null;
      actions.append(button(cancel, () => dialog.close()), go); form.append(actions); dialog.append(form);
      form.addEventListener('submit', event => { event.preventDefault(); result = values; dialog.close(); });
      dialog.addEventListener('close', () => { dialog.remove(); resolve(result); }, {once:true});
      (document.querySelector('.eng') || document.body).append(dialog); dialog.showModal();
    });
  }
  window.EngagementEditor = {mount, review, ask, planOf, roundSeconds, choicesOf, KINDS, TYPE_NAMES,
    kit:{element, icon, button, iconButton, tile, field, segments, toggle, select, duration, timeItems}};
})();
