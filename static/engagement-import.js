/* Turn pasted text or a file into proposed questions. A written question list is
   read here in the browser; AI is a separate, explicit choice. Nothing is saved. */
(function () {
  'use strict';
  const {element, icon, button, field, segments, toggle} = window.EngagementEditor.kit;
  const LIMIT = 40000, MAX = 20;
  const QUESTION = /^(?:q(?:uestion)?\s*)?\d{1,3}\s*[.):]\s+(.+)$/i, LABELLED = /^q(?:uestion)?\s*[.:]\s*(.+)$/i;
  const OPTION = /^(\*|✓|✔|✅|\[x\]|\[ ?\])?\s*\(?([a-h])\s*[.):]\s*(.+)$/i, BULLET = /^(?:(\[x\]|✓|✔|✅)|\[ ?\]|[-•*–])\s+(.+)$/i;
  const ANSWER = /^(?:correct\s+)?(?:answers?|ans)(?:\s*key)?\s*[:=-]\s*(.+)$/i, WHY = /^(?:explanation|why|reason|note)\s*[:-]\s*(.+)$/i;
  const MARK = /\s*(?:\((?:correct|right)\)|\[(?:correct|right)\]|✓|✔|✅|\*)\s*$/i;

  /* Drop subtitle numbering and times from .vtt and .srt transcripts. */
  function plain(text) {
    const lines = text.replace(/^\uFEFF/, '').split(/\r\n?|\n/), kept = [];
    if (!lines.some(line => line.includes('-->'))) return lines.join('\n').trim();
    lines.forEach((line, index) => {
      const value = line.trim();
      if (!value || /^(WEBVTT|NOTE|STYLE|REGION)\b/.test(value) || value.includes('-->') || (lines[index + 1] || '').includes('-->')) return;
      kept.push(value.replace(/^<v ([^>]+)>/, '$1: ').replace(/<[^>]+>/g, ''));
    });
    return kept.join('\n').trim();
  }
  function table(text) {
    const rows = [[]]; let cell = '', quoted = false;
    for (let index = 0; index < text.length; index++) {
      const char = text[index];
      if (quoted) { if (char !== '"') cell += char; else if (text[index + 1] === '"') { cell += '"'; index++; } else quoted = false; }
      else if (char === '"') quoted = true;
      else if (char === ',') { rows[rows.length - 1].push(cell.trim()); cell = ''; }
      else if (char === '\n') { rows[rows.length - 1].push(cell.trim()); cell = ''; rows.push([]); }
      else if (char !== '\r') cell += char;
    }
    rows[rows.length - 1].push(cell.trim()); return rows.filter(row => row.some(Boolean));
  }
  function finish(item) {
    const answer = (item.answer || '').trim(), truth = value => /^(true|false)$/i.test(value);
    let options = item.options.map(value => value.slice(0, 150)), correct = [...new Set(item.correct)];
    if (answer) {
      const letters = /^[a-h](?:\s*(?:,|&|and|\/)\s*[a-h])*[.)]?$/i.test(answer) ? answer.toLowerCase().replace(/and/g, ',').match(/[a-h]/g).map(value => value.charCodeAt(0) - 97) : null;
      const same = options.findIndex(value => value.toLocaleLowerCase() === answer.replace(/^[a-h][.)]\s*/i, '').toLocaleLowerCase());
      if (letters && options.length) correct = letters.filter(index => index < options.length);
      else if (same >= 0) correct = [same];
      else if (!options.length && truth(answer)) { options = ['True', 'False']; correct = [/^true$/i.test(answer) ? 0 : 1]; }
      else if (!options.length) { options = [answer.slice(0, 150), '']; correct = [0]; }
    }
    const base = {prompt:item.prompt.trim().slice(0, 500), ...(item.why ? {explanation:item.why.slice(0, 1000)} : {})};
    if (options.length === 2 && options.every(truth) && options[0].toLowerCase() !== options[1].toLowerCase())
      return {...base, type:'true_false', correct:correct.map(index => options[index].toLowerCase() === 'true' ? 0 : 1)};
    options = options.slice(0, 8); correct = correct.filter(index => index < options.length).sort();
    return {...base, type:correct.length > 1 ? 'multi' : 'single', options, correct};
  }
  /* Read a question list: numbered or "?" questions, lettered or bulleted answers,
     and a marked or stated correct answer. */
  function parse(raw) {
    const text = plain(raw), head = text.split('\n')[0] || '';
    if (/^"?question"?\s*,/i.test(head)) {
      const [names, ...rows] = table(text), at = names.map(name => name.toLowerCase());
      const answer = at.findIndex(name => /^(correct|answer|correct answer)$/.test(name)), why = at.findIndex(name => /^(explanation|why)$/.test(name));
      return rows.filter(row => row[0]).map(row => finish({prompt:row[0], options:row.filter((value, index) => index && index !== answer && index !== why && value), correct:[], answer:answer < 0 ? '' : row[answer], why:why < 0 ? '' : row[why]}));
    }
    const items = []; let item = null, last = '';
    const begin = prompt => { item = {prompt, options:[], correct:[], answer:'', why:''}; items.push(item); last = 'prompt'; };
    for (const source of text.split('\n')) {
      const line = source.trim(); if (!line) { if (last === 'prompt' && item?.prompt.endsWith('?')) last = 'done'; continue; }
      let match;
      if (item && (match = line.match(ANSWER))) { item.answer = match[1]; last = 'answer'; }
      else if (item && (match = line.match(WHY))) { item.why = match[1]; last = 'why'; }
      else if (item && ((match = line.match(OPTION)) || (match = line.match(BULLET)))) {
        const value = match[match.length - 1], ticked = /^(\*|✓|✔|✅|\[x\])$/i.test(match[1] || '') || MARK.test(value);
        if (ticked) item.correct.push(item.options.length);
        item.options.push(value.replace(MARK, '').trim()); last = 'option';
      } else if ((match = line.match(QUESTION)) || (match = line.match(LABELLED))) begin(match[1]);
      else if (item && last === 'prompt' && !item.prompt.endsWith('?')) item.prompt += ' ' + line;
      else if (line.endsWith('?')) begin(line);
      else if (item && last === 'why') item.why += ' ' + line;
    }
    return items.map(finish).filter(entry => entry.prompt);
  }

  function open({kind, kinds, fresh, ai, use, draft}) {
    const dialog = element('dialog', null, 'eng-dialog eng-import-dialog'), form = element('form'), heading = element('h2', 'Import questions'); heading.id = 'eng-import-title'; dialog.setAttribute('aria-labelledby', heading.id);
    let how = 'list', chosen = kind, working = false, closed = false;
    dialog.addEventListener('close', () => { closed = true; dialog.remove(); }, {once:true});
    const body = element('div', null, 'eng-stack'), notice = element('p', '', 'eng-hint'); notice.setAttribute('role', 'status');
    const text = element('textarea'); text.name = 'source'; text.rows = 10; text.maxLength = LIMIT; text.setAttribute('aria-label', 'Text to import');
    const file = element('input'); file.type = 'file'; file.accept = '.txt,.md,.csv,.vtt,.srt,text/plain,text/csv,text/vtt'; file.name = 'file';
    async function take(source) {
      if (!source) return;
      if (source.size > 1024 * 1024) { notice.textContent = 'Choose a text file smaller than 1 MB.'; return; }
      const value = plain(await source.text()); text.value = value.slice(0, LIMIT);
      notice.textContent = value.length > LIMIT ? `Only the first ${LIMIT.toLocaleString()} characters were kept. Import the rest separately.` : '';
    }
    file.addEventListener('change', () => take(file.files[0]));
    text.addEventListener('dragover', event => event.preventDefault());
    text.addEventListener('drop', event => { if (event.dataTransfer?.files?.length) { event.preventDefault(); take(event.dataTransfer.files[0]); } });
    const count = element('input'); count.type = 'number'; count.name = 'count'; count.min = '1'; count.max = String(MAX); count.value = '8';
    const amount = field('How many at most?', count, `Up to ${MAX}.`); let consent = false;
    const agree = toggle('Send this text to the AI service', false, value => { consent = value; }, 'It goes to the AI service your Admin connected. Do not include private information.');
    const about = element('p', '', 'eng-hint'), go = element('button', 'Find questions', 'btn'); go.type = 'submit';
    function describe() {
      about.textContent = {list:'For text that is already a list of questions. Mark the right answer with * or write “Answer: B”.',
        extract:'AI finds the questions that were asked in a transcript, with their answers.', propose:'AI writes new questions about what was said in a transcript or article.'}[how];
      amount.hidden = agree.hidden = how === 'list'; go.textContent = how === 'propose' ? 'Write questions' : 'Find questions';
      text.placeholder = how === 'list' ? '1. Which planet is largest?\nA) Mars\nB) Jupiter *\nC) Venus' : 'Paste the transcript here, or drop a file';
    }
    function ask() {
      heading.textContent = 'Import questions'; body.replaceChildren();
      if (kinds.length > 1 && fresh) body.append(segments('Import as', [['quiz', 'Quiz'], ['poll', 'Poll']], chosen, value => { chosen = value; }));
      if (ai) body.append(segments('Kind of text', [['list', 'Question list'], ['extract', 'Transcript'], ['propose', 'Write new ones']], how, value => { how = value; describe(); }));
      const actions = element('div', null, 'eng-dialog-actions'); actions.append(button('Cancel', () => dialog.close()), go);
      body.append(about, text, field('Or choose a file', file, 'Text, Markdown, CSV, or VTT and SRT subtitles.'), amount, agree, notice, actions); describe();
    }
    function show(items, meta) {
      heading.textContent = 'Review the questions'; const kept = new Set(items.keys()), list = element('div', null, 'eng-proposals');
      const add = button('', () => { const picked = items.filter((_, index) => kept.has(index)); dialog.close(); use(picked, {...meta, kind:chosen}); }, {style:'primary'});
      const update = () => { add.textContent = `Add ${kept.size} to the draft`; add.disabled = !kept.size; };
      items.forEach((item, index) => {
        const row = element('label', null, 'eng-proposal'), pick = element('input'), words = element('div'); pick.type = 'checkbox'; pick.checked = true;
        pick.addEventListener('change', () => { if (pick.checked) kept.add(index); else kept.delete(index); row.classList.toggle('eng-dropped', !pick.checked); update(); });
        words.append(element('strong', item.prompt)); const answers = element('ul');
        (item.type === 'true_false' ? ['True', 'False'] : item.options || []).filter(Boolean).forEach((value, at) => {
          const line = element('li', value); if ((item.correct || []).includes(at)) { line.classList.add('eng-right'); line.append(icon('check', 15)); } answers.append(line); });
        words.append(answers); if (item.evidence) words.append(element('blockquote', item.evidence, 'eng-evidence'));
        const problem = chosen === 'quiz' && !(item.correct || []).length ? 'No correct answer found. Tick it in the editor.' : item.type !== 'true_false' && (item.options || []).filter(Boolean).length < 2 ? 'Add more answers in the editor.' : '';
        if (problem) { const line = element('p', null, 'eng-tip'); line.append(icon('warn', 15), document.createTextNode(problem)); words.append(line); }
        row.append(pick, words); list.append(row);
      });
      const actions = element('div', null, 'eng-dialog-actions'); actions.append(button('Back', ask), add); update();
      body.replaceChildren(element('p', meta.ai ? 'Written by AI. Check every answer against your own knowledge before using it.' : 'Untick anything you do not want.', 'eng-hint'),
        ...(meta.note ? [element('p', meta.note, 'eng-hint')] : []), list, actions); dialog.scrollTop = 0;
    }
    form.addEventListener('submit', async event => {
      event.preventDefault(); if (working) return;
      const source = plain(text.value); notice.textContent = '';
      if (!source) { notice.textContent = 'Paste some text or choose a file first.'; text.focus(); return; }
      if (how === 'list') {
        const found = parse(source).slice(0, 100).map(item => chosen === 'quiz' ? item : {...item, correct:[], ...(!(item.options || []).filter(Boolean).length && item.type === 'single' ? {type:'text'} : {})});
        if (!found.length) { notice.textContent = 'No questions were found. Start each question on its own line with a number, or end it with a question mark.'; return; }
        show(found, {title:''}); return;
      }
      const number = Number(count.value);
      if (!Number.isInteger(number) || number < 1 || number > MAX) { notice.textContent = `Choose 1 to ${MAX} questions.`; count.focus(); return; }
      if (!consent) { notice.textContent = 'Turn on “Send this text to the AI service” first.'; return; }
      working = true; go.disabled = true; notice.textContent = 'Reading the text. This can take a minute…';
      try {
        const result = await draft({source, count:number, kind:chosen === 'quiz' ? 'quiz' : 'poll', mode:how, disclose:true});
        if (!closed) show(result.questions, {title:result.title, ai:true, note:result.dropped ? `${result.dropped} more ${result.dropped === 1 ? 'suggestion was' : 'suggestions were'} left out because the text did not support them.` : ''});
      } catch (error) { notice.textContent = error?.message || 'AI is unavailable. You can still import a question list.'; }
      finally { working = false; go.disabled = false; }
    });
    form.append(heading, body); dialog.append(form); ask(); (document.querySelector('.eng') || document.body).append(dialog); dialog.showModal(); text.focus(); return dialog;
  }
  window.EngagementImport = {open, parse, plain};
})();
