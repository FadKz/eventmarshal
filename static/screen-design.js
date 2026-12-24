/* Event Operations › Screen design: pick a template, adjust it, choose graphics
   for single sections, preview any part of the day and publish to the room.
   Edits are kept as a draft. The room screen changes only on Publish. */
(function () {
  'use strict';
  const esc = value => EM.esc(value == null ? '' : value);
  const LABELS = {
    backdrop: {plain: 'Plain', aurora: 'Glow', spotlight: 'Spotlight', waves: 'Waves', grid: 'Neon grid', rings: 'Rings', confetti: 'Confetti', dots: 'Dots', shapes: 'Shapes', petals: 'Flowers', hills: 'Hills', frame: 'Frame', stripes: 'Stripes', rays: 'Rays', stars: 'Stars'},
    font: {system: 'Clean', grotesk: 'Bold', serif: 'Elegant', condensed: 'Scoreboard', rounded: 'Friendly', slab: 'Bookish', mono: 'Code', wide: 'Wide'},
    corners: {soft: 'Soft', round: 'Round', square: 'Square'},
    graphics: {illustrated: 'Illustrations', sticker: 'Stickers', outline: 'Line drawings', geometric: 'Patterns', icons: 'Line icons', none: 'None'},
    arrangement: {split: 'Side by side', centered: 'Centred', poster: 'Poster', panel: 'Colour panel', tiles: 'Tiles'},
    logo_size: {small: 'Small', medium: 'Medium', large: 'Large'},
    layout: {auto: 'Automatic', hero: 'Large title', agenda: 'Steps and agenda', countdown: 'Countdown', programme: 'Whole day'}
  };
  const SAMPLES = {quiz: ['quiz', 'Quiz results'], awards: ['awards', 'Winners'], holding: ['star', 'Holding screen']};
  const NAMES = {arrival: 'Badge', welcome: 'Door', keynote: 'Microphone', panel: 'Panel', workshop: 'Tools', coffee: 'Coffee', lunch: 'Meal', networking: 'People', quiz: 'Quiz',
    vote: 'Ballot', question: 'Questions', pitch: 'Rocket', judging: 'Checklist', awards: 'Trophy', music: 'Music', photo: 'Camera', travel: 'Location', closing: 'Finish flag', star: 'Star'};
  const S = {root: null};
  const $ = selector => S.root.querySelector(selector);
  const copy = value => JSON.parse(JSON.stringify(value));
  const same = (a, b) => JSON.stringify(a) === JSON.stringify(b);

  // ── preview ──
  function send() {
    const frame = $('#design-frame')?.contentWindow;
    if (!frame || !S.ready) return;
    // The room screen gets sections by agenda position, as the server sends them.
    const design = {...S.design, sections: S.data.agenda.map(item => S.design.sections[item.id] || null)};
    frame.postMessage({type: 'eventmarshal:design', design, index: S.index, sample: S.sample}, location.origin);
  }
  function onMessage(event) {
    if (event.origin === location.origin && event.data?.type === 'eventmarshal:design-ready' && event.source === $('#design-frame')?.contentWindow) { S.ready = true; send(); }
  }
  function fit() {
    const box = $('#design-stage'), frame = $('#design-frame');
    if (box && frame) frame.style.transform = 'scale(' + box.clientWidth / 1600 + ')';
  }

  // ── editing ──
  function change(edit, {rebuild = false, note = S.note} = {}) {
    edit(S.design);
    S.note = note;
    S.changes++;
    send();
    rebuild ? controls() : status();
    clearTimeout(S.timer);
    S.timer = setTimeout(save, 900);
  }
  async function call(body) {
    S.data = await S.options.post('/api/desk/design', {revision: S.data.revision, ...body});
  }
  function save() {
    clearTimeout(S.timer);
    // One write at a time; edits made meanwhile are saved right after.
    return S.saving = (S.saving || Promise.resolve()).then(async () => {
      if (!S.root || S.saved === S.changes || EM.profile?.isPreview) return;
      const at = S.changes;
      try {
        await call({action: 'save', design: S.design, note: S.note, by: S.note ? 'designer' : ''});
        S.saved = at; S.problem = '';
      } catch (error) { problem(error); }
      if (S.root) status();
    });
  }
  function problem(error) {
    S.problem = error.status === 409 ? 'Someone else changed the design. Reload to see their version, or keep editing and publish yours.' : error.message;
    S.conflict = error.status === 409;
  }
  const dirty = () => !same(S.design, S.data.published);

  function status(message) {
    const pending = dirty();
    $('#design-status').textContent = message || S.problem || (pending ? (S.saved === S.changes ? 'Draft saved. The room still shows the published design.' : 'Saving draft…') : 'The room shows this design.');
    $('#design-publish').disabled = S.busy || !pending;
    // An edit made now would be lost when the answer arrives.
    $('#design-controls').inert = $('#design-section').inert = Boolean(S.busy);
    $('#design-discard').hidden = !pending;
    $('#design-reload').hidden = !S.conflict;
    $('#design-restore').hidden = pending || !S.data.can_restore;
    $('#design-note').hidden = !S.note;
    $('#design-note').textContent = S.note;
  }

  async function act(action, message) {
    if (S.busy) return;
    S.busy = true;
    status('Working…');
    let text = '';
    try {
      clearTimeout(S.timer);
      await S.saving;
      // After a conflict, publishing is a decision to use this version.
      if (S.conflict) S.data.revision = (await S.options.get('/api/desk/design')).revision;
      await call(action === 'publish' ? {action, design: S.design} : {action});
      S.design = copy(S.data.published); S.note = ''; S.problem = ''; S.conflict = false; S.saved = S.changes;
      text = message;
    } catch (error) { problem(error); }
    S.busy = false;
    if (!S.root) return;
    controls(); send(); status(text);
  }

  // ── designer ──
  // Colours that carry the logo: strong ones first, near-greys ignored.
  async function logoColours() {
    if (!S.data.logo) return [];
    const image = new Image();
    image.src = S.data.logo.url;
    try { await image.decode(); } catch { return []; }
    const canvas = document.createElement('canvas');
    canvas.width = canvas.height = 64;
    const context = canvas.getContext('2d');
    context.drawImage(image, 0, 0, 64, 64);
    const pixels = context.getImageData(0, 0, 64, 64).data, bins = new Map();
    for (let i = 0; i < pixels.length; i += 4) {
      const [r, g, b, a] = pixels.slice(i, i + 4), high = Math.max(r, g, b), low = Math.min(r, g, b);
      if (a < 128 || high < 50 || (high - low) / high < .28) continue;
      const span = high - low, hue = (high === r ? (g - b) / span + 6 : high === g ? (b - r) / span + 2 : (r - g) / span + 4) % 6;
      const key = Math.round(hue * 2) % 12, bin = bins.get(key) || [0, 0, 0, 0];
      bins.set(key, [bin[0] + 1, bin[1] + r, bin[2] + g, bin[3] + b]);
    }
    return [...bins.values()].sort((a, b) => b[0] - a[0]).filter((bin, n) => n === 0 || bin[0] > 24).slice(0, 2)
      .map(([n, r, g, b]) => '#' + [r, g, b].map(v => Math.round(v / n).toString(16).padStart(2, '0')).join(''));
  }
  const COLOURS = {red: '#ff5a52', coral: '#ff7a66', orange: '#ff9838', amber: '#ffb52e', gold: '#e9bf6b', yellow: '#ffd84d', lime: '#b6e34b', green: '#5fd07a', mint: '#7fe8bd', teal: '#2ed3c6',
    turquoise: '#33d6d0', cyan: '#27e0ff', blue: '#4b9dff', navy: '#6f95ff', indigo: '#8ea2ff', purple: '#b07cff', violet: '#a78bff', pink: '#ff7ac0', magenta: '#ff4fd0', white: '#f2f2f4', silver: '#cfd6e0'};
  const MOODS = [[/wedding|reception|invitation/, 'ivory'], [/hackathon|coding|code|terminal|engineer/, 'terminal'], [/film|cinema|fashion|media|noir/, 'noir'], [/space|star|galaxy|cosmic/, 'galaxy'],
    [/quiz|game|arcade|neon|retro|esport|trivia/, 'arcade'], [/gala|award|dinner|elegant|luxur|formal|black.tie|ceremony/, 'gala'], [/book|literary|culture|museum|paper/, 'paper'],
    [/flower|floral|blossom|spring|wellness/, 'blossom'], [/beach|summer|ocean|sea\b|coast/, 'coast'], [/school|classroom|seminar|lecture|student/, 'seminar'], [/energy|fire|sport|race/, 'ember'],
    [/family|kids|festival|party|fun|playful|celebrat|colou?rful|bright/, 'festival'], [/garden|nature|green|outdoor|sustainab|organic|charity/, 'garden'],
    [/keynote|launch|minimal|simple|stage|bold/, 'keynote'], [/summit|conference|tech|developer|corporate|professional|business/, 'summit'], [/workshop|meetup|community|makers?|training|hack/, 'studio']];
  // The light design closest to each dark one, for when light is asked for.
  const LIGHT = {midnight: 'daylight', summit: 'daylight', galaxy: 'playground', gala: 'ivory', keynote: 'paper', noir: 'paper', studio: 'coast', arcade: 'citrus', ember: 'citrus', festival: 'playground', garden: 'meadow', terminal: 'seminar'};
  function suggest(prompt, colours) {
    const words = prompt.toLowerCase(), about = words + ' ' + S.data.event.toLowerCase() + ' ' + S.data.agenda.map(item => item.title).join(' ').toLowerCase();
    const light = /\b(light|white|daylight|daytime|airy|pastel|cream|ivory)\b/.test(words);
    const found = (MOODS.find(([mood]) => mood.test(words)) || MOODS.find(([mood]) => mood.test(about)) || [0, 'midnight'])[1], id = light && LIGHT[found] || found;
    const design = fromTemplate(id), named = words.match(/[a-z]+/g)?.filter(word => COLOURS[word] && !(light && word === 'white')).map(word => COLOURS[word]) || [];
    const [accent, accent2] = named.length ? named : colours;
    if (accent) design.accent = accent;
    if (accent2) design.accent2 = accent2;
    const welcome = S.data.agenda.find(item => EM.liveTheme.guess(item.title) === 'welcome');
    if (welcome) design.sections[welcome.id] = {icon: 'auto', layout: 'programme'};
    const label = S.data.templates.find(t => t.id === id).label;
    return {design, note: 'Started from ' + label + (named.length ? ' with the colours you named' : colours.length ? ' with colours from your logo' : '') +
      '. Each section gets a graphic that fits its title' + (welcome ? ', and the welcome shows the whole day.' : '.')};
  }
  async function designIt() {
    if (S.busy) return;
    const prompt = $('#design-prompt').value.trim();
    S.prompt = prompt; S.busy = true;
    $('#design-ask').disabled = true;
    $('#design-ask').textContent = 'Designing…';
    status('Designing…');
    let result, failure = '';
    try {
      const colours = await logoColours();
      result = S.data.ai ? await S.options.post('/api/desk/design-ai', {prompt, colours}) : suggest(prompt, colours);
    } catch (error) { failure = error.message; }
    S.busy = false;
    if (!S.root) return;
    if (result) change(() => { S.design = result.design; }, {rebuild: true, note: result.note || 'A new design is ready to review.'});
    else { controls(); $('#design-ai-status').textContent = failure; }
    $('#design-ask').focus({preventScroll: true});
  }

  // ── view ──
  function fromTemplate(id) {
    const {label, description, id: _, ...look} = S.data.templates.find(t => t.id === id);
    return {template: id, ...look, motion: S.design?.motion ?? true, logo_size: S.design?.logo_size || 'medium',
      show: {clock: true, progress: true, next: true, ...S.design?.show}, sections: copy(S.design?.sections || {})};
  }
  function swatch(template) {
    const look = EM.liveTheme.vars(template), style = Object.entries(look).map(([k, v]) => k + ':' + String(v).replace(/"/g, "'")).join(';');
    return '<button type="button" class="design-template" data-template="' + template.id + '" aria-pressed="' + (S.design.template === template.id) + '" title="' + esc(template.description) + '">' +
      '<span class="design-swatch" style="' + style + '" data-arrangement="' + template.arrangement + '">' + (template.backdrop === 'aurora' ? '' : EM.liveTheme.backdrop(template.backdrop)) + '<b>Aa</b><i></i>' + EM.liveTheme.art('keynote', template.graphics) + '</span>' +
      '<strong>' + esc(template.label) + '</strong></button>';
  }
  const picker = (name, value = S.design[name]) => '<label class="field">' + ({backdrop: 'Backdrop', font: 'Title type', corners: 'Corners', graphics: 'Graphics', arrangement: 'Arrangement', logo_size: 'Logo size'})[name] +
    '<select data-field="' + name + '">' + S.data.options[name].map(option => '<option value="' + option + '"' + (option === value ? ' selected' : '') + '>' + LABELS[name][option] + '</option>').join('') + '</select></label>';
  const colour = (name, label) => '<label class="design-colour"><input type="color" data-colour="' + name + '" value="' + esc(S.design[name]) + '"><span>' + label + '</span></label>';
  const toggle = (name, label, on) => '<label class="chk"><input type="checkbox" data-toggle="' + name + '"' + (on ? ' checked' : '') + '> ' + label + '</label>';

  function sectionPanel() {
    if (S.sample) return '<p class="small mut">' + ({quiz: 'Sample question. Your own quiz uses the same colours and type.', awards: 'Sample teams. The podium appears when winners are published.', holding: 'Shown when you press Holding screen in Run of show.'})[S.sample] + '</p>';
    const item = S.data.agenda[S.index];
    if (!item) return '<p class="small mut">Add agenda items to choose their graphics.</p>';
    const chosen = S.design.sections[item.id] || {icon: 'auto', layout: 'auto'}, automatic = EM.liveTheme.guess(item.title);
    const fixed = {pitch: 'pitch', scores: 'scores', final: 'Final', awards: 'awards', prep: 'preparation'}[item.scene];
    return '<h3>' + esc(item.title) + '</h3>' +
      (fixed ? '<p class="small mut">This section uses the ' + fixed + ' scene, so its layout is set. The graphic appears in agendas and Up next.</p>' :
        '<label class="field">What it shows<select data-section="layout">' + S.data.options.layout.map(option => '<option value="' + option + '"' + (option === chosen.layout ? ' selected' : '') + '>' + LABELS.layout[option] + '</option>').join('') + '</select></label>') +
      '<div class="design-icons" role="group" aria-label="Section graphic">' + S.data.options.icon.map(icon =>
        '<button type="button" data-icon="' + icon + '" aria-pressed="' + (icon === chosen.icon) + '" title="' + (icon === 'auto' ? 'Automatic' : NAMES[icon] || icon) + '">' +
        (icon === 'auto' ? '<span>Auto</span>' : EM.liveTheme.mark(icon)) + '<span class="design-sr">' + (icon === 'auto' ? 'Automatic, ' + (NAMES[automatic] || automatic) : NAMES[icon] || icon) + '</span></button>').join('') + '</div>';
  }

  function strip() {
    $('#design-strip').innerHTML = S.data.agenda.map((item, index) => '<button type="button" data-index="' + index + '" aria-pressed="' + (!S.sample && index === S.index) + '">' +
      EM.liveTheme.mark(EM.liveTheme.section({sections: [S.design.sections[item.id]]}, item, 0).icon) + '<span><time>' + esc(item.time) + '</time>' + esc(item.title) + '</span></button>').join('') +
      Object.entries(SAMPLES).map(([key, [icon, label]]) => '<button type="button" data-sample="' + key + '" aria-pressed="' + (S.sample === key) + '">' + EM.liveTheme.mark(icon) + '<span><time>Sample</time>' + label + '</span></button>').join('');
  }
  function controls() {
    if (!S.root) return;
    const restore = EM.focusedControl ? EM.focusedControl(S.root) : null;
    $('#design-controls').innerHTML =
      '<section class="card design-ai"><h2>Design it for me</h2><label class="field" for="design-prompt">Describe the look you want<textarea id="design-prompt" rows="2" maxlength="600" placeholder="Warm and elegant for an awards dinner, in our gold and navy">' + esc(S.prompt || '') + '</textarea></label>' +
      '<button type="button" class="btn" id="design-ask">' + (S.data.ai ? 'Design with AI' : 'Suggest a look') + '</button><p class="small mut" id="design-ai-status" role="status">' +
      (S.data.ai ? 'The AI sees your event name, venue, agenda titles and logo colours. You review the result before the room sees it.' :
        'AI is not connected on this server. Suggestions come from your words, agenda and logo colours.') + '</p></section>' +
      '<section class="card"><h2>Templates</h2>' + ['light', 'dark'].map(group => '<h3>' + (group === 'light' ? 'Light' : 'Dark') + '</h3><div class="design-templates">' +
        S.data.templates.filter(t => EM.liveTheme.tone(t) === group).map(swatch).join('') + '</div>').join('') + '</section>' +
      '<section class="card"><h2>Style</h2><div class="design-colours">' + colour('accent', 'Main colour') + colour('accent2', 'Second colour') + colour('background', 'Background') + '</div>' +
      (S.data.logo ? '<button type="button" class="btn ghost sm" id="design-match">Match the logo colours</button>' : '') +
      '<div class="design-fields">' + ['arrangement', 'graphics', 'backdrop', 'font', 'corners'].map(name => picker(name)).join('') + (S.data.logo ? picker('logo_size') : '') + '</div>' +
      '<div class="design-toggles">' + toggle('motion', 'Gentle motion', S.design.motion) + toggle('clock', 'Clock', S.design.show.clock) + toggle('progress', 'Day progress', S.design.show.progress) + toggle('next', 'Up next', S.design.show.next) + '</div>' +
      (S.data.logo ? '' : '<p class="small mut">Add your event logo in Admin, under Event basics. It replaces the event name at the top left.</p>') + '</section>';
    $('#design-section').innerHTML = sectionPanel();
    strip();
    status();
    restore?.();
  }

  function onClick(event) {
    const hit = name => event.target.closest('[data-' + name + ']')?.dataset[name];
    const template = hit('template'), icon = hit('icon'), index = hit('index'), sample = hit('sample');
    if (template) change(() => { S.design = fromTemplate(template); }, {rebuild: true, note: ''});
    else if (icon) section({icon});
    else if (index !== undefined) { S.index = Number(index); S.sample = ''; view(); }
    else if (sample) { S.sample = sample; view(); }
    else if (event.target.id === 'design-ask') designIt();
    else if (event.target.id === 'design-match') logoColours().then(found => {
      if (!S.root) return;
      if (!found.length) return status('The logo has no strong colours to use.');
      change(design => { design.accent = found[0]; if (found[1]) design.accent2 = found[1]; }, {rebuild: true});
    });
    else if (event.target.id === 'design-publish') act('publish', 'Published. The room screen updates in a couple of seconds.');
    else if (event.target.id === 'design-discard') { if (confirm('Discard this draft and go back to the published design?')) act('discard', 'Draft discarded.'); }
    else if (event.target.id === 'design-restore') act('restore', 'The previous design is back on the room screen.');
    else if (event.target.id === 'design-reload') { const {root, options} = S; EM.screenDesign.unmount(); EM.screenDesign.mount(root, options); }
  }
  function view() {
    for (const button of S.root.querySelectorAll('#design-strip button')) button.setAttribute('aria-pressed', String(S.sample ? button.dataset.sample === S.sample : button.dataset.index === String(S.index)));
    $('#design-section').innerHTML = sectionPanel();
    send();
  }
  function section(values) {
    const item = S.data.agenda[S.index];
    change(design => {
      const next = {icon: 'auto', layout: 'auto', ...design.sections[item.id], ...values};
      if (next.icon === 'auto' && next.layout === 'auto') delete design.sections[item.id]; else design.sections[item.id] = next;
    });
    for (const button of S.root.querySelectorAll('[data-icon]')) button.setAttribute('aria-pressed', String(button.dataset.icon === (design(item).icon)));
    strip();
  }
  const design = item => S.design.sections[item.id] || {icon: 'auto', layout: 'auto'};
  function onInput(event) {
    const field = event.target;
    if (field.dataset.colour) change(d => { d[field.dataset.colour] = field.value; });
    else if (event.type !== 'change') return;
    else if (field.dataset.field) change(d => { d[field.dataset.field] = field.value; });
    else if (field.dataset.toggle === 'motion') change(d => { d.motion = field.checked; });
    else if (field.dataset.toggle) change(d => { d.show[field.dataset.toggle] = field.checked; });
    else if (field.dataset.section) section({layout: field.value});
  }

  EM.screenDesign = {
    get mounted() { return Boolean(S.root); },
    async mount(root, options) {
      const host = document.createElement('div');
      host.className = 'screen-design';
      root.replaceChildren(host);
      Object.assign(S, {root: host, options, ready: false, busy: false, saving: null, changes: 0, saved: 0, problem: '', conflict: false, index: 0, sample: '', prompt: ''});
      let data;
      try { await S.closing; data = await options.get('/api/desk/design'); } catch (error) { if (S.root === host) { host.textContent = error.message; } return; }
      if (S.root !== host) return;
      S.data = data;
      S.design = null;
      S.design = copy(data.draft || data.published);
      S.note = data.draft_note;
      const url = new URL(options.url());
      url.searchParams.set('studio', '1');
      host.innerHTML = '<div class="design-main"><div id="design-stage"><iframe id="design-frame" title="Room screen preview" tabindex="-1" src="' + esc(url.href) + '"></iframe></div>' +
        '<div class="design-bar"><p id="design-status" role="status"></p><button type="button" class="btn ghost" id="design-reload" hidden>Reload</button><button type="button" class="btn ghost" id="design-restore" hidden>Restore previous design</button>' +
        '<button type="button" class="btn ghost" id="design-discard" hidden>Discard draft</button><button type="button" class="btn" id="design-publish">Publish to screen</button></div>' +
        '<p id="design-note" class="design-note" hidden></p><div id="design-strip" role="group" aria-label="Preview a section"></div><section class="card" id="design-section"></section></div><div id="design-controls"></div>';
      host.addEventListener('click', onClick);
      host.addEventListener('input', onInput);
      host.addEventListener('change', onInput);
      addEventListener('message', onMessage);
      if (typeof ResizeObserver !== 'undefined') { S.observer = new ResizeObserver(fit); S.observer.observe($('#design-stage')); }
      controls(); fit();
    },
    unmount() {
      if (!S.root) return;
      clearTimeout(S.timer);
      removeEventListener('message', onMessage);
      S.observer?.disconnect();
      const {options, design, note, saving} = S, unsaved = S.data && S.saved !== S.changes && !S.conflict && !EM.profile?.isPreview;
      S.root = null;
      // The last edit is still a draft worth keeping. A new visit waits for it.
      S.closing = Promise.resolve(saving).then(() => unsaved && options.post('/api/desk/design',
        {action: 'save', revision: S.data.revision, design, note, by: note ? 'designer' : ''})).catch(() => {});
    }
  };
})();
