// Admin › People & access › Self-registration: open or close the public form.
EM.signupAdmin = {
  dirty: false,
  async mount(root, {get, post, setStatus}) {
    const esc = EM.esc;
    const data = await get('/api/admin/signup');
    const s = data.settings;
    let fields = s.fields.map(f => ({...f}));
    this.dirty = false;
    const draw = () => {
      const blocked = data.available;
      root.innerHTML = '<section class="card" id="signup-admin"><h2>Self-registration</h2>' +
        '<p class="small mut">People sign themselves up on a public page. They get an email with a link, and their place on the roster and their sign-in are created when they open it. Without teams, the event grows as people register; with Judging on, only open places can be taken.</p>' +
        (blocked ? '<p class="error" role="status">' + esc(blocked) + '</p>' : '') +
        '<p><strong>' + data.registered + '</strong> registered' + (s.capacity ? ' of ' + s.capacity : '') + (data.full ? ' · Full' : '') + '</p>' +
        '<p class="small">Registration page: <a href="' + esc(data.url) + '" target="_blank" rel="noopener">' + esc(data.url) + '</a></p>' +
        '<form id="signup-form">' +
        '<label><input type="checkbox" name="open"' + (s.open ? ' checked' : '') + (blocked && !s.open ? ' disabled' : '') + '> Registration is open</label>' +
        '<label class="field">Limit (0 means no limit)<input type="number" name="capacity" min="0" max="1000" value="' + s.capacity + '"></label>' +
        '<label class="field">Introduction (optional)<textarea name="intro" rows="2" maxlength="500">' + esc(s.intro) + '</textarea></label>' +
        '<label class="field">Consent text (optional; people must tick it to register)<textarea name="consent" rows="3" maxlength="1000" placeholder="For example: I agree that the organisers keep my details for this event.">' + esc(s.consent) + '</textarea></label>' +
        '<h3>Questions</h3><p class="small mut">Up to 5 short questions, answered in up to 200 characters. Name, email and organisation are always asked.</p>' +
        '<div id="signup-fields">' + fields.map((f, i) => '<div class="row" data-field="' + i + '"><input class="grow" type="text" maxlength="80" aria-label="Question ' + (i + 1) + '" data-k="label" value="' + esc(f.label) + '" placeholder="Question">' +
          '<label><input type="checkbox" data-k="required"' + (f.required ? ' checked' : '') + '> Required</label><button type="button" class="btn ghost sm" data-remove="' + i + '">Remove</button></div>').join('') + '</div>' +
        '<div class="row"><button type="button" class="btn ghost sm" id="signup-add"' + (fields.length >= 5 ? ' disabled' : '') + '>Add a question</button></div>' +
        '<div class="row"><button class="btn" type="submit" id="signup-save">Save registration settings</button><a class="btn ghost" href="/api/admin/signup.csv" download>Download registrations</a></div>' +
        '<p role="alert" id="signup-error" class="error"></p></form></section>';
      const form = root.querySelector('#signup-form');
      form.addEventListener('input', () => { this.dirty = true; });
      root.querySelectorAll('[data-field]').forEach(row => row.querySelectorAll('[data-k]').forEach(input => input.oninput = input.onchange = () => {
        const f = fields[+row.dataset.field]; f[input.dataset.k] = input.type === 'checkbox' ? input.checked : input.value; this.dirty = true;
      }));
      root.querySelectorAll('[data-remove]').forEach(b => b.onclick = () => { fields.splice(+b.dataset.remove, 1); this.dirty = true; draw(); });
      root.querySelector('#signup-add').onclick = () => { fields.push({id: '', label: '', required: false}); this.dirty = true; draw(); };
      form.onsubmit = async event => {
        event.preventDefault();
        const button = root.querySelector('#signup-save'); button.disabled = true; root.querySelector('#signup-error').textContent = '';
        try {
          const used = new Set(fields.map(f => f.id).filter(Boolean));
          const ids = fields.map(f => { if (f.id) return f.id; let n = 1; while (used.has('q' + n)) n++; used.add('q' + n); return 'q' + n; });
          const result = await post('/api/admin/signup', {revision: s.revision, open: form.elements.open.checked,
            capacity: Number(form.elements.capacity.value) || 0, intro: form.elements.intro.value, consent: form.elements.consent.value,
            fields: fields.map((f, i) => ({id: ids[i], label: f.label, required: !!f.required}))});
          Object.assign(data, result); Object.assign(s, result.settings); fields = s.fields.map(f => ({...f})); this.dirty = false; draw();
          setStatus?.('Registration settings saved.');
        } catch (error) { root.querySelector('#signup-error').textContent = error.message; button.disabled = false; }
      };
    };
    draw();
  }
};
