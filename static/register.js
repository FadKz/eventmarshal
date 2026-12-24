// Public self-registration form. Nothing is created until the person opens the emailed link.
(() => {
  const $ = id => document.getElementById(id);
  const esc = value => String(value ?? '').replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'})[c]);
  const call = async (path, body) => {
    const response = await fetch(path, body ? {method: 'POST', cache: 'no-store', credentials: 'same-origin',
      headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body)} : {cache: 'no-store', credentials: 'same-origin'});
    let data = {}; try { data = await response.json(); } catch (error) {}
    if (!response.ok) { const error = new Error(data.error || 'Could not reach the event. Try again.'); error.status = response.status; throw error; }
    return data;
  };
  let form;
  call('/api/access/signup').then(data => {
    form = data;
    $('register-title').textContent = data.event ? 'Register for ' + data.event : 'Register';
    $('register-when').textContent = [data.date, data.venue].filter(Boolean).join(' · ');
    if (!data.open) { $('register-status').textContent = 'Registration is closed for this event.'; return; }
    if (data.full) { $('register-status').textContent = 'Sorry, registration is full.'; return; }
    $('register-status').textContent = '';
    if (data.intro) { $('register-intro').textContent = data.intro; $('register-intro').hidden = false; }
    $('register-questions').innerHTML = (data.fields || []).map(field => '<label class="event-field">' + esc(field.label) +
      (field.required ? '' : ' (optional)') + '<input type="text" data-question="' + esc(field.id) + '" maxlength="200"' + (field.required ? ' required' : '') + '></label>').join('');
    if (data.consent) { $('register-consent').textContent = data.consent; $('register-consent-field').hidden = false; $('register-form').elements.consent.required = true; }
    $('register-form').hidden = false;
  }).catch(error => { $('register-status').textContent = error.status === 404 ? 'Registration is not available for this event.' : error.message; });

  $('register-form').onsubmit = async event => {
    event.preventDefault();
    const f = event.currentTarget;
    $('register-error').textContent = '';
    if (!f.reportValidity()) return;
    const answers = {};
    f.querySelectorAll('[data-question]').forEach(input => { answers[input.dataset.question] = input.value; });
    const body = {name: f.elements.name.value, email: f.elements.email.value, organisation: f.elements.organisation.value, answers};
    if (form?.consent) body.consent = f.elements.consent.checked;
    if (f.elements.website.value) body.website = f.elements.website.value;
    $('register-submit').disabled = true;
    try {
      const result = await call('/api/access/signup/start', body);
      f.hidden = true; $('register-intro').hidden = true;
      $('register-title').textContent = 'Check your email';
      $('register-status').textContent = result.message;
    } catch (error) { $('register-error').textContent = error.message; }
    finally { $('register-submit').disabled = false; }
  };
})();
