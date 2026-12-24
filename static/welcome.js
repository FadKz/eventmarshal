// One-time invite and email sign-in links. The secret stays in the URL fragment, so it never
// reaches server logs, and nothing is used until the person presses Continue.
(() => {
  const $ = id => document.getElementById(id);
  const match = /^#(invite|email|setup|signup)=([A-Za-z0-9_-]{43})(?:\.(\d{6}))?$/.exec(location.hash);
  history.replaceState(null, '', '/welcome');
  const post = async (path, body) => {
    const response = await fetch(path, {method: 'POST', cache: 'no-store', credentials: 'same-origin',
      headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body)});
    let data = {}; try { data = await response.json(); } catch (error) {}
    if (!response.ok) { const error = new Error(data.error || 'Could not reach the event. Try again.'); error.status = response.status; throw error; }
    return data;
  };
  const signedIn = () => {
    try {
      sessionStorage.removeItem('eventmarshal:profile-token');
      sessionStorage.removeItem('eventmarshal:profile-context');
      localStorage.setItem('eventmarshal:access-event', Date.now() + ':' + Math.random());
    } catch (error) {}
    location.replace('/home#passkeys');
  };
  const stuck = () => { $('welcome-signin').hidden = false; };
  const failed = error => { $('welcome-error').textContent = error.status ? error.message : 'Could not reach the event. Try again.'; };
  // The link could not be opened at all: say so in the title and offer the sign-in page.
  const unopened = error => {
    $('welcome-status').textContent = '';
    if ([400, 403, 404, 409, 410].includes(error.status)) $('welcome-title').textContent = 'This link does not work';
    failed(error); stuck();
  };
  if (!match || (match[1] === 'email') !== Boolean(match[3])) {
    $('welcome-title').textContent = 'This link does not work';
    stuck();
    $('welcome-status').textContent = 'It is incomplete. Open the latest link from your email, or ask the event Admin for a new one.';
    return;
  }
  const [, kind, secret, code] = match;
  if (kind === 'email') {
    $('welcome-title').textContent = 'Sign in';
    $('welcome-status').textContent = '';
    $('welcome-email').hidden = false;
    $('welcome-email').onsubmit = async event => {
      event.preventDefault(); $('welcome-error').textContent = '';
      try { await post('/api/access/email/verify', {flow: secret, code}); signedIn(); } catch (error) { failed(error); stuck(); }
    };
    return;
  }
  if (kind === 'signup') {
    post('/api/access/signup/peek', {token: secret}).then(pending => {
      $('welcome-title').textContent = 'Confirm your registration';
      $('welcome-status').textContent = '';
      $('welcome-signup-detail').textContent = pending.name + (pending.event ? ', press Continue to confirm your place at ' + pending.event + '.' : ', press Continue to confirm your place.');
      $('welcome-signup').hidden = false;
    }).catch(unopened);
    $('welcome-signup').onsubmit = async event => {
      event.preventDefault(); $('welcome-error').textContent = ''; $('welcome-signup-continue').disabled = true;
      try {
        await post('/api/access/signup/confirm', {token: secret});
        try { localStorage.setItem('eventmarshal:access-event', Date.now() + ':' + Math.random()); } catch (error) {}
        location.replace('/participant');
      } catch (error) { failed(error); }
      finally { $('welcome-signup-continue').disabled = false; }
    };
    return;
  }
  if (kind === 'setup') {
    post('/api/access/setup/peek', {token: secret}).then(setup => {
      $('welcome-title').textContent = 'Set up Admin for ' + setup.label;
      $('welcome-status').textContent = '';
      $('welcome-code-field').hidden = !setup.code_required;
      $('welcome-code').required = setup.code_required;
      $('welcome-setup').hidden = false;
    }).catch(unopened);
    $('welcome-setup').onsubmit = async event => {
      event.preventDefault(); $('welcome-error').textContent = ''; $('welcome-setup-continue').disabled = true;
      const code = $('welcome-code').value.trim();
      try { await post('/api/access/setup/start', {token: secret, ...(code ? {code} : {})}); signedIn(); }
      catch (error) { failed(error); }
      finally { $('welcome-setup-continue').disabled = false; }
    };
    return;
  }
  post('/api/access/invite/peek', {token: secret}).then(invite => {
    $('welcome-title').textContent = 'Welcome, ' + invite.label;
    $('welcome-status').textContent = '';
    $('welcome-roles').textContent = 'You are invited to: ' + invite.roles.join(', ') + '.';
    $('welcome-invite').hidden = false;
  }).catch(unopened);
  $('welcome-invite').onsubmit = async event => {
    event.preventDefault(); $('welcome-error').textContent = ''; $('welcome-accept').disabled = true;
    const password = $('welcome-password').value;
    try { await post('/api/access/invite/accept', {token: secret, ...(password ? {password} : {})}); signedIn(); }
    catch (error) { failed(error); }
    finally { $('welcome-accept').disabled = false; }
  };
})();
