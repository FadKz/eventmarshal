/* Admin › Event basics: what the event is, when and where, and which modules it uses. */
(function () {
  'use strict';
  const ZONES = ['UTC', 'Europe/London', 'Europe/Dublin', 'Europe/Paris', 'Europe/Berlin', 'Europe/Madrid', 'Europe/Rome',
    'Europe/Amsterdam', 'Europe/Stockholm', 'Europe/Athens', 'Europe/Istanbul', 'Asia/Dubai', 'Asia/Riyadh', 'Asia/Qatar',
    'Asia/Kolkata', 'Asia/Singapore', 'Asia/Hong_Kong', 'Asia/Tokyo', 'Australia/Sydney', 'Pacific/Auckland',
    'Africa/Cairo', 'Africa/Johannesburg', 'Africa/Lagos', 'America/New_York', 'America/Chicago', 'America/Denver',
    'America/Los_Angeles', 'America/Toronto', 'America/Sao_Paulo', 'America/Mexico_City'];
  const esc = value => EM.esc(value == null ? '' : value);
  const state = {dirty: false, busy: false, data: null, root: null, options: null};

  function zones(current) {
    let all = ZONES;
    try { if (Intl.supportedValuesOf) all = ['UTC', ...Intl.supportedValuesOf('timeZone')]; } catch (error) { /* older browsers */ }
    return [...new Set([current, ...all].filter(Boolean))];
  }

  function moduleRow(module, chosen, record) {
    const on = chosen[module.id];
    const locked = record.modules[module.id] && module.locked;
    return '<li><label class="event-module"><input type="checkbox" name="module" value="' + esc(module.id) + '"' + (on ? ' checked' : '') +
      (locked ? ' disabled' : '') + '><span><strong>' + esc(module.label) + '</strong><span class="small mut">' + esc(DESCRIPTIONS[module.id]) +
      '</span>' + (locked ? '<span class="small warn-text">' + esc(module.locked) + '</span>' : '') + '</span>' +
      '<span class="ui-pill' + (on ? ' ok' : '') + '">' + (on ? 'On' : 'Off') + '</span></label></li>';
  }

  const DESCRIPTIONS = {
    judging: 'Teams, judging stations, score sheets, the Final and awards. Adds the Judge and Judging Operations dashboards.',
    quiz: 'Live quiz questions on phones, with standings on the room screen.',
    engagement: 'Questions and polls sent to the audience, with results on the room screen.'
  };

  function render() {
    const {event: record, templates, modules, agenda_conflicts: conflicts} = state.data;
    const form = state.form || {...record, modules: {...record.modules}, starter_agenda: false};
    state.form = form;
    const template = templates.find(t => t.id === form.type) || templates[0];
    const willConflict = !form.modules.judging && !form.starter_agenda && conflicts.length;
    state.root.innerHTML =
      '<form id="event-basics" class="card" novalidate><h2>Event basics</h2>' +
      '<p class="small mut">These details appear on every screen, in the guest guide and in emails. Live and Rehearsal share them.</p>' +
      '<div class="form-grid">' +
      '<label class="field">Event name<input name="name" required maxlength="120" value="' + esc(form.name) + '"></label>' +
      '<label class="field">Venue<input name="venue" maxlength="160" value="' + esc(form.venue) + '" placeholder="Optional"></label>' +
      '<label class="field">Start date<input type="date" name="start_date" value="' + esc(form.start_date) + '"></label>' +
      '<label class="field">End date<input type="date" name="end_date" value="' + esc(form.end_date) + '" placeholder="Same day"></label>' +
      '<label class="field">Time zone<input name="timezone" list="event-zones" required value="' + esc(form.timezone) + '"></label>' +
      '<datalist id="event-zones">' + zones(form.timezone).map(zone => '<option value="' + esc(zone) + '">').join('') + '</datalist>' +
      '</div>' +
      '<fieldset class="event-templates"><legend>Event type</legend>' + templates.map(item =>
        '<label class="event-template"><input type="radio" name="type" value="' + esc(item.id) + '"' + (item.id === form.type ? ' checked' : '') + '>' +
        '<span><strong>' + esc(item.label) + '</strong><span class="small mut">' + esc(item.description) + '</span></span></label>').join('') +
      '</fieldset>' +
      '<fieldset><legend>Modules</legend><p class="small mut">Turning a module off hides it everywhere and keeps its data. Turn it back on to bring everything back.</p>' +
      '<ul class="readiness-list event-modules">' + modules.map(module => moduleRow(module, form.modules, record)).join('') + '</ul></fieldset>' +
      (template.starter_agenda ? '<label class="event-starter"><input type="checkbox" name="starter_agenda"' + (form.starter_agenda ? ' checked' : '') +
        '> Replace the agenda with the ' + esc(template.label) + ' starter agenda. The current agenda stays in content history.</label>' : '') +
      (willConflict ? '<div class="operations-note" role="note"><strong>With Judging off, these agenda items need another scene:</strong><ul>' +
        conflicts.map(item => '<li>' + esc(item.time) + ' ' + esc(item.title) + ' (' + esc(item.scene) + ')</li>').join('') +
        '</ul><p class="small">Change them in Agenda, or start from the starter agenda.</p></div>' : '') +
      '<div class="row section-tools"><button class="btn" id="event-save"' + (state.busy ? ' disabled' : '') + '>Save event basics</button>' +
      '<span class="small mut" id="event-status" role="status" aria-live="polite"></span></div></form>';
    const node = state.root.querySelector('#event-basics');
    node.addEventListener('input', change);
    node.addEventListener('change', change);
    node.addEventListener('submit', save);
  }

  function change(event) {
    const field = event.target;
    const form = state.form;
    if (field.name === 'module') form.modules[field.value] = field.checked;
    else if (field.name === 'type') {
      form.type = field.value;
      const template = state.data.templates.find(t => t.id === field.value);
      // A new event type starts from its own modules; the Admin can still change them.
      for (const module of state.data.modules) if (!(state.data.event.modules[module.id] && module.locked)) form.modules[module.id] = template.modules[module.id];
      form.starter_agenda = false;
    } else if (field.name === 'starter_agenda') form.starter_agenda = field.checked;
    else if (field.name) form[field.name] = field.value;
    state.dirty = true;
    if (event.type === 'change' && ['module', 'type', 'starter_agenda'].includes(field.name)) render();
  }

  async function save(event) {
    event.preventDefault();
    if (state.busy) return;
    const form = state.form, status = state.root.querySelector('#event-status');
    if (!form.name.trim()) { status.textContent = 'Enter the event name.'; return; }
    state.busy = true;
    state.root.querySelector('#event-save').disabled = true;
    status.textContent = 'Saving…';
    try {
      const body = {revision: state.data.event.revision, name: form.name, venue: form.venue, start_date: form.start_date,
        end_date: form.end_date, timezone: form.timezone, type: form.type, modules: form.modules, starter_agenda: !!form.starter_agenda};
      state.data = await state.options.post('/api/admin/event', body);
      state.form = null;
      state.dirty = false;
      state.busy = false;
      render();
      state.root.querySelector('#event-status').textContent = 'Saved.';
      state.options.onSaved?.(state.data);
    } catch (error) {
      state.busy = false;
      const button = state.root.querySelector('#event-save');
      if (button) button.disabled = false;
      status.textContent = error.status === 409 && /changed/.test(error.message) ? error.message + ' Your changes are still in the form.' : error.message;
      if (error.status === 409 && /changed/.test(error.message)) {
        try { state.data = Object.assign(await state.options.get('/api/admin/event'), {}); } catch (reload) { /* keep the form */ }
      }
    }
  }

  EM.eventBasics = {
    get dirty() { return state.dirty; },
    get busy() { return state.busy; },
    async mount(root, options) {
      state.root = root;
      state.options = options;
      state.form = null;
      state.dirty = false;
      state.data = await options.get('/api/admin/event');
      if (state.root === root) render();
    },
    unmount() { state.root = null; state.form = null; state.dirty = false; }
  };
})();
