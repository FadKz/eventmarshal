(() => {
  const $ = id => document.getElementById(id);
  const esc = EM.esc;
  const api = '/api/registration';
  const PAGE_SIZE = 40, RECENT_WINDOW = 600, AUTO_QR = 'eventmarshal:desk-auto-qr';
  let state, editor, handoff, selected, receipt, busy = false, generation = 0, request = 0, applied = 0;
  let filter = 'all', shown = PAGE_SIZE, cursor = null, statusTimer;
  // Check-ins on their way to the server, by place. They never block the next arrival,
  // and stay here until the connection is back if it drops.
  const pending = new Map();
  let flushing = false;

  function status(message, brief=false) {
    clearTimeout(statusTimer);
    $('registration-status').textContent = message;
    if (brief) statusTimer = setTimeout(() => { $('registration-status').textContent = ''; }, 5000);
  }
  // Teams are optional: shown only while Judging is on or teams have more than one person.
  const grouped = () => state?.people?.grouped !== false;
  const judging = () => state?.people?.judging !== false;
  const organisation = team => team.partner && team.partner !== 'Team ' + team.pair ? team.partner : '';
  function teamRef(team) {
    if (!grouped()) return organisation(team);
    return 'Team ' + team.pair + (judging() && team.station ? ' · Station ' + team.station + ' · Round ' + team.round : '');
  }
  // A walk-in needs no slot when the event has room to grow, or no teams to choose from.
  const quickWalkIn = () => !grouped() || (state?.people?.growable && !openSlots().length);
  const canAdd = () => !state.roster_locked && (openSlots().length > 0 || !!state.people?.growable);
  function openSlots() {
    return state.teams.flatMap(team => team.members.filter(member => !member.name).map(member => ({team, member})));
  }

  const normalize = value => String(value || '').normalize('NFD').replace(/[\u0300-\u036f]/g,'').toLowerCase();
  const words = value => normalize(value).split(/[^\p{L}\p{N}]+/u).filter(Boolean);
  const firstName = name => name.trim().split(/\s+/)[0];
  const plural = (count, one, many) => count + ' ' + (count === 1 ? one : many);
  const listNames = names => names.length < 2 ? names.join('') : names.slice(0, -1).join(', ') + ' and ' + names.at(-1);
  function timeLabel(value) { return value ? new Date(value * 1000).toLocaleTimeString([], {hour:'2-digit',minute:'2-digit'}) : ''; }
  const keyOf = (team, person) => team.pair + ':' + person.id;
  function resolve(key) {
    const [pair, member] = (key || '').split(':').map(Number);
    const team = state?.teams.find(item => item.pair === pair);
    const person = team?.members.find(item => item.id === member);
    return person?.name ? {team,person} : null;
  }
  // The code a guest shows on their phone. Scanners that type like a keyboard work too.
  function readCode(text) {
    const match = /^(EM-CHECKIN:)?([0-9A-Z]{4})[- ]?([0-9A-Z]{4})$/.exec(String(text || '').trim().toUpperCase());
    if (!match) return null;
    const code = (match[2] + match[3]).replace(/O/g,'0').replace(/[IL]/g,'1');
    const item = state ? everyone().find(({person}) => person.code === code) : null;
    // Eight letters can also be a name, so without the prefix only a known code counts.
    return item || match[1] ? {item: item || null} : null;
  }
  const everyone = () => state.teams.flatMap(team => team.members.filter(person => person.name).map(person => ({team, person})));

  // ── finding people ────────────────────────────────────────────────

  // Edit distance with swapped neighbours, stopping once it passes the limit.
  function distance(a, b, limit) {
    if (Math.abs(a.length - b.length) > limit) return limit + 1;
    let before = [], last = Array.from({length: b.length + 1}, (_, i) => i);
    for (let i = 1; i <= a.length; i++) {
      const row = [i];
      for (let j = 1; j <= b.length; j++) {
        const same = a[i-1] === b[j-1];
        row[j] = Math.min(last[j] + 1, row[j-1] + 1, last[j-1] + (same ? 0 : 1));
        if (i > 1 && j > 1 && a[i-1] === b[j-2] && a[i-2] === b[j-1]) row[j] = Math.min(row[j], before[j-2] + 1);
      }
      if (Math.min(...row) > limit) return limit + 1;
      before = last; last = row;
    }
    return last[b.length];
  }
  function close(typed, word) {
    const limit = typed.length >= 7 ? 2 : typed.length >= 4 ? 1 : 0;
    return limit > 0 && typed[0] === word[0] && Math.min(distance(typed, word, limit), distance(typed, word.slice(0, typed.length), limit)) <= limit;
  }
  /* 0 means no match. Scores under 10 mean at least one word only looks similar. */
  function score({team, person}, query) {
    const asked = words(query);
    if (!asked.length) return 1;
    const code = readCode(query);
    if (code) return code.item?.person === person ? 100 : 0;
    if (grouped() && /^\d+$/.test(query.trim())) return team.pair === Number(query) ? 100 : 0;
    const name = words(person.name), rest = words([team.partner, teamRef(team)].join(' '));
    const joined = name.join('');
    let total = 0, similar = false;
    for (const word of asked) {
      const best = name.includes(word) ? 100 : name.some(item => item.startsWith(word)) ? 80 : joined.includes(word) ? 50 :
        rest.some(item => item.startsWith(word)) ? 40 : rest.some(item => item.includes(word)) ? 30 : 0;
      if (best) total += best;
      else if (name.some(item => close(word, item))) similar = true;
      else return 0;
    }
    return similar ? 5 : 10 + total / asked.length;
  }
  const byName = (a, b) => a.person.name.localeCompare(b.person.name,undefined,{sensitivity:'base'}) || a.team.pair-b.team.pair || a.person.id-b.person.id;
  const isIn = (team, person) => pending.has(keyOf(team, person)) ? pending.get(keyOf(team, person)).checked_in : person.checked_in;
  const FILTERS = {
    all: {label: () => 'Everyone', test: () => true},
    waiting: {label: () => 'Waiting', test: ({person}) => !person.checked_in},
    present: {label: () => 'Checked in', test: ({person}) => person.checked_in},
    access: {label: () => 'Here, not signed in', test: ({person}) => person.checked_in && !person.signed_in_at},
    incomplete: {label: () => 'Teams with space', when: () => grouped(), test: ({team}) => team.members.some(member => !member.name)},
  };
  function found() {
    const query = $('registration-search').value;
    const matches = everyone().map(item => ({...item, score: score(item, query)})).filter(item => item.score);
    // Similar spellings only help when nothing matches as typed.
    const exact = matches.filter(item => item.score >= 10);
    const pool = !query.trim() ? matches : exact.length ? exact : matches;
    const rows = pool.filter(FILTERS[filter].test);
    rows.sort((a, b) => query.trim() ? b.score - a.score || a.person.checked_in - b.person.checked_in || byName(a, b)
      : a.person.checked_in - b.person.checked_in || byName(a, b));
    return {rows, query: query.trim(), similar: !!query.trim() && !exact.length && matches.length > 0, hidden: pool.length - rows.length};
  }

  // ── drawing the desk ──────────────────────────────────────────────

  function control(team, person, action, label, style='ghost') {
    const locked = state.roster_locked && ['move','swap','correct'].includes(action);
    return '<button type="button" class="btn sm '+style+'" data-action="'+action+'" data-slot="'+keyOf(team, person)+'"'+
      (locked ? ' disabled' : '')+' aria-label="'+esc(label+': '+person.name)+'">'+esc(label)+'</button>';
  }
  function working(value) {
    $('registration-list').setAttribute('aria-busy',String(value));
    document.querySelectorAll('.registration [data-action], #registration-detail [data-action], #registration-form button[type=submit], #add-participant, #refresh-registration').forEach(button => {
      if (value) { if (!Object.hasOwn(button.dataset,'wasDisabled')) button.dataset.wasDisabled=String(button.disabled); button.disabled=true; }
      else if (Object.hasOwn(button.dataset,'wasDisabled')) { button.disabled=button.dataset.wasDisabled==='true';delete button.dataset.wasDisabled; }
    });
  }
  // Replace a list without taking the focus away from the button someone is on.
  function draw(node, html) {
    if (node.drawn === html && node.innerHTML) return;
    const active = node.contains(document.activeElement) ? document.activeElement.dataset : null;
    node.innerHTML = html;
    node.drawn = html;
    if (active?.slot) [...node.querySelectorAll('[data-slot="' + active.slot + '"]')].find(item => item.dataset.action === active.action)?.focus();
  }
  const waitingMates = (team, except) => team.members.filter(member => member.name && member.id !== except && !isIn(team, member));
  const initials = name => { const parts = name.trim().split(/\s+/); return (parts[0][0] + (parts.length > 1 ? parts.at(-1)[0] : '')).toUpperCase(); };
  function stateLine(team, person) {
    const moving = pending.get(keyOf(team, person));
    if (moving) return moving.queued ? 'Not saved yet, waiting for a connection' : 'Saving…';
    if (!person.checked_in) return 'Waiting';
    return 'Here' + (person.checked_in_at ? ' since ' + timeLabel(person.checked_in_at) : '') + (person.signed_in_at === null ? ' · not signed in' : '');
  }
  function row(item, twins) {
    const {team, person} = item, key = keyOf(team, person), moving = pending.get(key), inside = isIn(team, person);
    const about = [organisation(team), grouped() ? teamRef(team) : ''].filter(Boolean).join(' · ');
    return '<li class="registration-person'+(inside?' present':'')+(cursor===key?' chosen':'')+'">'+
      '<span class="registration-avatar" aria-hidden="true">'+(inside?'✓':esc(initials(person.name)))+'</span>'+
      '<button type="button" class="registration-who" data-action="details" data-slot="'+key+'"><strong>'+esc(person.name)+'</strong>'+
      (about?'<span>'+esc(about)+'</span>':'')+(inside || moving ? '<span class="registration-state">'+esc(stateLine(team, person))+'</span>' : '')+
      (twins.has(normalize(person.name))?'<span class="registration-twin">Same name as someone else. Check the '+(grouped()?'team':'organisation')+'.</span>':'')+'</button>'+
      (moving ? (moving.queued ? control(team,person,'cancel','Don’t save') : '') : inside ? '' : control(team,person,'checkin','Check in',''))+'</li>';
  }
  function twinNames(people) {
    const seen = new Set(), twins = new Set();
    for (const {person} of people) { const key = normalize(person.name); (seen.has(key) ? twins : seen).add(key); }
    return twins;
  }
  function renderList(people) {
    const {rows, query, similar, hidden} = found();
    if (cursor && !rows.some(item => keyOf(item.team, item.person) === cursor)) cursor = null;
    const twins = twinNames(people);
    let html = '';
    if (rows.length) {
      if (similar) html += '<p class="registration-note">Nobody matches “'+esc(query)+'” exactly. Did you mean:</p>';
      html += '<ul class="registration-people" aria-label="People">'+rows.slice(0, shown).map(item => row(item, twins)).join('')+'</ul>';
      if (rows.length > shown) html += '<button type="button" class="btn ghost" data-more>Show '+(rows.length-shown)+' more</button>';
    } else if (!people.length) {
      html += '<div class="registration-empty"><h3>Nobody is on the list yet</h3><p>Add walk-ins as they arrive, or ask Admin to add the people you expect.</p></div>';
    } else if (hidden) {
      html += '';
    } else {
      html += '<div class="registration-empty"><h3>'+(query ? 'Nobody matches “'+esc(query)+'”' : filter === 'waiting' ? 'Everyone is here' : 'Nobody to show')+'</h3>'+
        (query ? '<p>Try part of the name, their organisation'+(grouped()?' or team number':'')+'.</p>' : '')+'</div>';
    }
    if (hidden && query) html += '<button type="button" class="btn ghost" data-everyone>'+plural(hidden, 'match', 'matches')+' outside “'+esc(FILTERS[filter].label())+'”. Show everyone</button>';
    if (query && !/^\d+$/.test(query) && !readCode(query) && (similar || !rows.length && !hidden) && canAdd())
      html += '<button type="button" class="btn ghost registration-add-typed" data-add-typed>Add “'+esc(query)+'” as a walk-in</button>';
    draw($('registration-list'), html);
    $('registration-count').textContent = plural(rows.length, 'person', 'people')+' shown';
    // One team on screen: offer to check the rest of it in together.
    const team = grouped() && query && !similar && rows.length && rows.every(item => item.team.pair === rows[0].team.pair) ? rows[0].team : null;
    const missing = team ? waitingMates(team) : [];
    $('registration-team').hidden = missing.length < 2;
    draw($('registration-team'), missing.length < 2 ? '' : '<p><strong>'+esc(teamRef(team))+'</strong><span>'+esc(listNames(missing.map(member => member.name)))+'</span></p>'+
      '<button type="button" class="btn" data-action="checkin-team" data-slot="'+team.pair+':0">Check in all '+missing.length+'</button>');
  }
  function renderSide(people) {
    const items = [];
    const partial = state.teams.filter(team => grouped() && team.members.some(member => member.name && isIn(team, member)) && waitingMates(team).length)
      .sort((a, b) => judging() && a.round - b.round || a.pair - b.pair);
    for (const team of partial.slice(0, 4)) items.push('<li><button type="button" data-find="'+team.pair+'"><strong>'+esc(teamRef(team))+'</strong><span>Waiting for '+
      esc(listNames(waitingMates(team).map(member => member.name)))+'</span></button></li>');
    if (partial.length > 4) items.push('<li><button type="button" data-filter="waiting"><strong>'+plural(partial.length-4, 'more team', 'more teams')+' incomplete</strong><span>See everyone still waiting</span></button></li>');
    const unsigned = people.filter(FILTERS.access.test).length;
    if (unsigned) items.push('<li><button type="button" data-filter="access"><strong>'+plural(unsigned, 'person here has', 'people here have')+' not signed in</strong><span>Show them their QR when they have a moment</span></button></li>');
    $('registration-attention').hidden = !items.length;
    draw($('registration-attention').querySelector('ul'), items.join(''));
    const recent = people.filter(({person}) => person.checked_in && person.checked_in_at).sort((a, b) => b.person.checked_in_at - a.person.checked_in_at).slice(0, 5);
    draw($('registration-recent').querySelector('ul'), recent.map(({team, person}) => '<li><button type="button" data-action="details" data-slot="'+keyOf(team, person)+'"><strong>'+esc(person.name)+'</strong><span>'+
      esc([timeLabel(person.checked_in_at), grouped() ? 'Team '+team.pair : organisation(team)].filter(Boolean).join(' · '))+'</span></button></li>').join('') || '<li class="mut">Nobody yet.</li>');
  }
  function renderDetail() {
    const item=resolve(selected);if(!item){if($('registration-detail').open)$('registration-detail').close();return;}
    const {team,person}=item, missing=waitingMates(team), moving=pending.get(selected);
    $('registration-detail-error').textContent='';
    $('registration-detail-content').innerHTML='<h2 id="registration-detail-title">'+esc(person.name)+'</h2>'+(organisation(team)?'<p>'+esc(organisation(team))+'</p>':'')+(grouped()?'<p class="registration-assignment">'+esc(teamRef(team))+'</p>':'')+(judging()&&team.scenario?'<p class="mut">'+esc(team.scenario)+'</p>':'')+
      '<p><span class="arrival-status '+(person.checked_in?'present':'')+'">'+esc(stateLine(team, person))+'</span></p><div class="row">'+
      (moving?'':control(team,person,'checkin',person.checked_in?'Undo check-in':'Check in',person.checked_in?'ghost':''))+control(team,person,'qr','Show sign-in QR',person.checked_in?'':'ghost')+
      (grouped()&&missing.length>1?'<button type="button" class="btn sm ghost" data-action="checkin-team" data-slot="'+team.pair+':0">Check in whole team</button>':'')+'</div>'+
      (grouped()?'<h3>Team</h3><ul class="registration-teammates">'+team.members.map(member=>'<li><strong>'+esc(member.name || 'Open place')+'</strong><span>'+(!member.name?'Available':esc(stateLine(team, member)))+'</span></li>').join('')+'</ul>':'')+
      '<p class="small mut">Confirm identity before sharing access. A QR is private, single-use and expires after five minutes.</p><details><summary>'+(grouped()?'Manage team &amp; access':'Manage name &amp; access')+'</summary><p class="small mut">'+(state.roster_locked?'Team changes are locked while judging is underway. Contact the Scoring Desk.':'Name or team changes require fresh participant access.')+'</p><div class="registration-secondary">'+
      control(team,person,'correct','Correct name')+(grouped()?control(team,person,'move','Move to an open place')+control(team,person,'swap','Swap participants'):'')+
      (person.has_password?control(team,person,'reset','Reset password')+control(team,person,'revoke','Revoke access'):control(team,person,'issue','Issue typed password'))+'</div></details>';
  }
  function renderReceipt() {
    const items = receipt ? receipt.keys.map(resolve) : [];
    if (!receipt || items.some((item, index) => !item?.person.checked_in || item.person.name !== receipt.names[index])) { receipt = null; $('registration-receipt').hidden = true; return; }
    const {team, person} = items[0], many = items.length > 1;
    const missing = grouped() ? waitingMates(team) : [];
    $('registration-receipt-title').textContent = listNames(receipt.names) + (many ? ' are checked in' : ' is checked in');
    $('registration-receipt-assignment').textContent = grouped() ? teamRef(team) : organisation(team);
    $('registration-receipt-team').textContent = missing.length ? 'Still waiting for ' + listNames(missing.map(member => member.name)) + '.'
      : grouped() && team.members.filter(member => member.name).length > 1 ? 'The whole team is here.' : '';
    draw($('registration-receipt-actions'), items.filter(({person: member}) => !member.signed_in_at)
      .map(({person: member}) => control(team, member, 'qr', many ? 'QR for ' + firstName(member.name) : 'Show sign-in QR', 'ghost')).join('') +
      missing.slice(0, 3).map(member => control(team, member, 'checkin', 'Check in ' + firstName(member.name) + ' too', 'ghost')).join('') +
      (many ? '' : control(team, person, 'undo', 'Undo')));
    $('registration-receipt').hidden = false;
  }
  function render() {
    const people = everyone();
    const present = people.filter(({person}) => person.checked_in).length;
    $('total-present').textContent = present;
    $('total-of').textContent = 'of ' + people.length + ' here';
    $('registration-bar').style.width = (people.length ? Math.round(100 * present / people.length) : 0) + '%';
    const lately = people.filter(({person}) => person.checked_in_at > Date.now()/1000 - RECENT_WINDOW).length, open = openSlots().length;
    $('registration-pace').textContent = [people.length - present ? (people.length - present) + ' still to come' : people.length ? 'Everyone is here' : '',
      lately ? lately + ' in the last 10 minutes' : '', open ? plural(open, 'open place', 'open places') : state.people?.growable ? 'room for walk-ins' : 'no open places'].filter(Boolean).join(' · ');
    $('add-participant').disabled = !canAdd();
    $('add-participant').title = canAdd() ? '' : state.roster_locked ? 'The list is locked while judging is underway.' : 'Every place is taken. Ask Admin about capacity.';
    if (FILTERS[filter].when && !FILTERS[filter].when()) filter = 'all';
    $('registration-filter').innerHTML = Object.entries(FILTERS).filter(([, item]) => !item.when || item.when()).map(([key, item]) =>
      '<button type="button" data-filter="'+key+'" aria-pressed="'+(key === filter)+'">'+esc(item.label())+' <span>'+people.filter(item.test).length+'</span></button>').join('');
    $('registration-app').hidden = false;
    $('registration-tools').hidden = false;
    $('registration-status').classList.add('floating');
    renderList(people);
    renderSide(people);
    renderReceipt();
    EM.operations?.mount($('registration-operations'));
    if($('registration-detail').open)renderDetail();
    if(busy)working(true);
  }

  function clearAccess() {
    handoff = null;
    $('registration-password').value = '';
    $('registration-qr').removeAttribute('src');
    $('registration-expiry').textContent = '';
    $('registration-copy-status').textContent = '';
    $('registration-copy-link').disabled = false;
    $('registration-signed-in').hidden = true;
  }

  function clear(message) {
    dismissReport();
    generation++;
    const lost = [...pending.values()].map(item => item.name);
    pending.clear();
    $('open-registration-report').disabled = false;
    busy = false;
    state = editor = selected = receipt = cursor = null;
    $('registration-receipt').hidden=true;
    if($('registration-detail').open)$('registration-detail').close();
    closeScanner();
    $('registration-app').hidden = true;
    $('registration-tools').hidden = true;
    $('registration-search').value = '';
    for (const node of [$('registration-list'), $('registration-team'), $('registration-receipt-actions'), ...document.querySelectorAll('.registration-side ul')]) { node.replaceChildren(); node.drawn = ''; }
    for (const id of ['registration-announce','registration-count','registration-receipt-title','registration-receipt-assignment','registration-receipt-team']) $(id).textContent = '';
    if ($('registration-edit').open) $('registration-edit').close();
    if ($('registration-access').open) $('registration-access').close();
    $('registration-lookalikes').replaceChildren();
    clearAccess();
    $('registration-status').classList.remove('floating');
    status(message + (lost.length ? ' These changes were not saved: ' + listNames(lost) + '.' : ''));
    $('registration-signin').hidden = false;
  }

  // Answers can arrive out of order: an older picture never replaces a newer one.
  function accept(value, serial) {
    if (serial < applied) return false;
    applied = serial;
    state = value;
    $('registration-updated').textContent='Updated '+timeLabel(Date.now()/1000);
    return true;
  }
  async function refresh(conflict=false) {
    if(busy && conflict !== true)return;
    const current = generation, serial=++request;
    try {
      const value = await EM.api(api);
      if (generation !== current || !accept(value, serial)) return;
      $('registration-signin').hidden = true;
      if (conflict !== true && !pending.size && !$('registration-status').classList.contains('floating')) status('');
      render();
    } catch (error) {
      if (generation !== current) return;
      if ([401,403].includes(error.status)) clear(error.message);
      else if (!pending.size) status(offline(error) ? 'No connection. The list may be out of date.' : error.message);
    }
  }

  function reportClock(zone, options) {
    try { return new Intl.DateTimeFormat('en-GB', {...options, timeZone: zone || 'UTC'}); }
    catch { return new Intl.DateTimeFormat('en-GB', {...options, timeZone: 'UTC'}); }
  }
  const deskTitle = document.title;

  function dismissReport() {
    document.body.classList.remove('registration-report-active');
    $('registration-report').hidden = true;
    $('registration-report-content').replaceChildren();
    document.title = deskTitle;
  }

  function reportMarkup(snapshot) {
    const reportDate = reportClock(snapshot.timezone, {day:'numeric', month:'short', year:'numeric', hour:'2-digit', minute:'2-digit'});
    const reportTime = reportClock(snapshot.timezone, {hour:'2-digit', minute:'2-digit'});
    const teamsOn = snapshot.people?.grouped !== false, judgingOn = snapshot.people?.judging !== false;
    const teams = [...snapshot.teams].sort((a,b)=>a.pair-b.pair);
    const roster = teams.flatMap(team=>team.members.filter(member=>member.name).map(member=>({team,member})));
    roster.sort((a,b)=>a.member.name.localeCompare(b.member.name,undefined,{sensitivity:'base'}) ||
      a.team.pair-b.team.pair || a.member.id-b.member.id);
    const present = roster.filter(({member})=>member.checked_in).length;
    const vacant = teams.reduce((sum,team)=>sum+team.members.filter(member=>!member.name).length,0);
    const stamp = esc(reportDate.format(new Date())) + ' event time';
    const mode = snapshot.rehearsal ? 'Rehearsal' : 'Live';
    const meta = '<p class="report-meta">' + mode + ' · Organizer copy · ' + stamp + '</p>';
    const registrationRows = roster.map(({team,member})=>{
      const arrival = member.checked_in ? 'Checked in' : 'Awaiting arrival';
      const time = member.checked_in && member.checked_in_at ? ' · ' + esc(reportTime.format(member.checked_in_at*1000)) : '';
      return '<tr><th scope="row" dir="auto">'+esc(member.name)+'</th><td dir="auto">'+esc(team.partner || '—')+
        '</td>'+(teamsOn?'<td>'+esc(team.pair)+'</td>':'')+'<td>'+arrival+time+'</td></tr>';
    }).join('');
    const assignmentRows = teams.map(team=>{
      const members = team.members.map(member=>'<li><bdi>'+esc(member.name || 'Open slot')+'</bdi></li>').join('');
      return '<tr><th scope="row">'+esc(team.pair)+'</th><td dir="auto">'+esc(team.partner || '—')+
        '</td><td><ul>'+members+'</ul></td>'+(judgingOn?'<td>Station '+esc(team.station)+'<br>Round '+esc(team.round)+
        '</td><td dir="auto">'+esc(team.scenario || '—')+'</td>':'')+'</tr>';
    }).join('');
    return '<h1 id="registration-report-title" tabindex="-1">EventMarshal Registration</h1>' + meta +
      '<p class="report-totals">'+present+' checked in · '+(roster.length-present)+' awaiting arrival · '+vacant+(teamsOn?(vacant===1?' open slot':' open slots'):(vacant===1?' open place':' open places'))+'</p>'+
      '<h2>Check-in list</h2><table aria-label="Alphabetical check-in list" class="report-check-in"><thead><tr>'+
      '<th scope="col">Participant</th><th scope="col">'+(teamsOn?'Company':'Organisation')+'</th>'+(teamsOn?'<th scope="col">Team</th>':'')+'<th scope="col">Arrival</th>'+
      '</tr></thead><tbody>'+(registrationRows || '<tr><td colspan="4">No participants registered.</td></tr>')+'</tbody></table>'+
      (!teamsOn ? '' : '<section class="report-assignment-page"><h2>Team assignments</h2>'+meta+
      '<table aria-label="Team assignments" class="report-assignments"><thead><tr>'+
      '<th scope="col">Team</th><th scope="col">Company</th><th scope="col">Participants</th>'+
      (judgingOn?'<th scope="col">Assignment</th><th scope="col">Scenario</th>':'')+'</tr></thead><tbody>'+
      (assignmentRows || '<tr><td colspan="5">No team slots configured.</td></tr>')+'</tbody></table></section>');
  }

  async function openReport() {
    if (busy || !state || $('open-registration-report').disabled) return;
    const current = generation;
    $('open-registration-report').disabled = true;
    try {
      const snapshot = await EM.api(api);
      if (generation !== current || EM.workspaceChanging) return;
      $('registration-report-content').innerHTML = reportMarkup(snapshot);
      $('registration-report').hidden = false;
      document.body.classList.add('registration-report-active');
      document.title = 'EventMarshal Registration and Team Assignments' + (snapshot.rehearsal ? ' - Rehearsal' : '');
      window.scrollTo(0,0);
      $('registration-report-title').focus();
    } catch (error) {
      if (generation !== current) return;
      if ([401,403].includes(error.status)) clear(error.message);
      else status(error.message);
    } finally {
      if (generation === current) $('open-registration-report').disabled = false;
    }
  }

  $('open-registration-report').onclick = openReport;
  $('close-registration-report').onclick = () => {
    dismissReport();
    $('open-registration-report').focus();
  };
  $('print-registration-report').onclick = () => {
    if (!$('registration-report').hidden && !EM.workspaceChanging) window.print();
  };

  // ── arrivals ──────────────────────────────────────────────────────

  const offline = error => error.name === 'TypeError' || [502,503,504].includes(error.status);
  function queueStatus() {
    const count = [...pending.values()].filter(item => item.queued).length;
    if (count) status('No connection. ' + plural(count, 'change is', 'changes are') + ' kept on this page and will be saved when it is back. Keep the page open.');
    return count;
  }
  /* Save one arrival, or several people from one team, without holding up the desk. */
  async function arrive(items, checkedIn, quick=false) {
    const fresh = items.filter(({team, person}) => !pending.has(keyOf(team, person)));
    if (!fresh.length) return;
    const batch = fresh.map(({team, person}) => ({key: keyOf(team, person), pair: team.pair, member: person.id, name: person.name, checked_in: checkedIn}));
    for (const entry of batch) pending.set(entry.key, entry);
    if ($('registration-detail').open) $('registration-detail').close();
    status('Saving…');
    render();
    if (quick) { $('registration-search').value = ''; cursor = null; shown = PAGE_SIZE; renderList(everyone()); $('registration-search').focus(); }
    if (await send(batch)) {
      if (!checkedIn) status(listNames(batch.map(entry => entry.name)) + ': check-in cleared.', true);
      else {
        // The receipt says it on screen; this says it to screen readers.
        status('');
        $('registration-announce').textContent = listNames(batch.map(entry => entry.name)) + ' checked in.';
        receipt = {keys: batch.map(entry => entry.key), names: batch.map(entry => entry.name)};
        renderReceipt();
        const dialog = document.querySelector('dialog[open]');
        if (!quick && receipt && !dialog && document.activeElement !== $('registration-search')) $('registration-receipt-title').focus();
        const only = batch.length === 1 && resolve(batch[0].key);
        if (only && $('registration-auto-qr').checked && !only.person.signed_in_at && !dialog && !busy) change({action:'qr', pair:only.team.pair, member:only.person.id, name:only.person.name});
      }
    }
  }
  async function send(batch) {
    const current = generation, serial = ++request;
    const people = batch.map(({pair, member, name}) => ({pair, member, name}));
    try {
      const result = await EM.api(api, {body: {action:'checkin', checked_in:batch[0].checked_in, ...(people.length === 1 ? people[0] : {people})}});
      if (generation !== current) return false;
      for (const entry of batch) if (pending.get(entry.key) === entry) pending.delete(entry.key);
      if (!accept(result.state, serial)) await refresh(true);
      if (generation !== current) return false;
      render();
      return true;
    } catch (error) {
      if (generation !== current) return false;
      if ([401,403].includes(error.status)) { clear(error.message); return false; }
      if (offline(error)) {
        for (const entry of batch) entry.queued = true;
        queueStatus();
        render();
        return false;
      }
      for (const entry of batch) if (pending.get(entry.key) === entry) pending.delete(entry.key);
      await refresh(true);
      if (generation === current) { render(); status('Not saved: ' + listNames(batch.map(entry => entry.name)) + '. ' + error.message); }
      return false;
    }
  }
  async function flush() {
    if (flushing || !state) return;
    const waiting = [...pending.values()].filter(item => item.queued);
    if (!waiting.length) return;
    flushing = true;
    let saved = 0;
    const current = generation;
    try {
      for (const entry of waiting) {
        if (generation !== current) return;
        if (pending.get(entry.key) !== entry) continue;
        entry.queued = false;
        if (await send([entry])) saved++;
        else if (entry.queued) return;
      }
      if (saved && generation === current && !queueStatus()) status('Back online. ' + plural(saved, 'change', 'changes') + ' saved.', true);
    } finally { flushing = false; }
  }

  async function change(body, errorNode) {
    if (busy || !state) return false;
    busy = true;
    const serial = ++request;working(true);
    const current = generation;
    status('Saving…');
    // A sign-in QR and a new person do not depend on what other desks are doing.
    const revision = ['qr','register','walk_in'].includes(body.action) ? {} : {revision: editor?.revision || state.revision};
    try {
      const result = await EM.api(api, {body: {...revision, ...body}});
      if (generation !== current) return false;
      if (!accept(result.state, serial)) await refresh(true);
      if (generation !== current) return false;
      if (body.action === 'walk_in') Object.assign(body, {pair: result.pair, member: result.member});
      render();
      status(result.qr_image ? '' : 'Saved.', true);
      if (['register','walk_in'].includes(body.action)) {
        if($('registration-edit').open)$('registration-edit').close();
        $('registration-search').value = '';
        const key = body.pair+':'+body.member, item = resolve(key);
        if (item && body.checked_in) receipt = {keys:[key], names:[item.person.name]};
        render();
        if (item && body.checked_in) $('registration-receipt-title').focus();
        else if (item) status(item.person.name + ' is on the list.', true);
      }
      if (result.password || result.qr_image) { if($('registration-detail').open)$('registration-detail').close(); showAccess(result,body); }
      return true;
    } catch (error) {
      if (generation !== current) return false;
      if ([401,403].includes(error.status)) clear(error.message);
      else {
        const message = offline(error) ? 'No connection. Nothing was saved, try again in a moment.' : error.message;
        if (error.status === 409) {
          await refresh(true);
          if (generation !== current) return false;
          // The list is fresh again, so the same dialog can be reviewed and sent.
          if (editor?.person && resolve(keyOf(editor.team, editor.person))?.person.name === editor.person.name) editor.revision = state.revision;
          if (editor?.action === 'register') lookalikes();
        }
        status(message);
        if (errorNode) errorNode.textContent = message;
      }
      return false;
    } finally {
      if (generation === current) {busy = false;working(false);}
    }
  }

  function showAccess(result, body) {
    clearAccess();
    const item=resolve(body.pair+':'+body.member);
    handoff = {...result, key: body.pair+':'+body.member, before: item?.person.signed_in_at || 0};
    $('registration-access-name').textContent = result.name+(item && teamRef(item.team)?' · '+teamRef(item.team):'');
    $('registration-qr-box').hidden = !result.qr_image;
    $('registration-password-box').hidden = !result.password;
    $('registration-password-box').open = !result.qr_image;
    if (result.qr_image) {
      $('registration-qr').src = result.qr_image;
      $('registration-expiry').textContent = 'Valid for one sign-in within five minutes.';
    }
    if (result.password) $('registration-password').value = result.password;
    $('registration-access').showModal();
  }
  // While a QR is on screen, watch for the phone to sign in.
  async function watchSignIn() {
    if (!handoff?.qr_image || !$('registration-access').open || document.hidden || !$('registration-signed-in').hidden) return;
    const watched = handoff;
    await refresh();
    if (handoff !== watched) return;
    if ((resolve(watched.key)?.person.signed_in_at || 0) > watched.before) {
      $('registration-qr-box').hidden = true;
      $('registration-qr').removeAttribute('src');
      $('registration-signed-in').hidden = false;
      watched.link = '';
    }
  }

  // ── scanning codes ────────────────────────────────────────────────

  let scan = null, decoder;
  function scanSays(tone, name, note, key) {
    $('registration-scan-result').dataset.tone = tone;
    $('registration-scan-name').textContent = name;
    $('registration-scan-note').textContent = note;
    $('registration-scan-undo').hidden = !key;
    $('registration-scan-undo').dataset.slot = key || '';
  }
  async function scanned(text) {
    const session = scan, now = Date.now();
    // A phone held in front of the camera is read many times a second.
    const repeated = session.last === text && now - session.seen < 3000;
    if (session.saving) return;
    session.last = text; session.seen = now;
    if (repeated) return;
    session.saving = true;
    try {
      if (!/^EM-CHECKIN:/i.test(text)) return scanSays('warn', 'Not a check-in code', 'Ask them to open Today on their event page.');
      if (!readCode(text)?.item) { await refresh(true); if (scan !== session) return; }
      const item = readCode(text)?.item;
      if (!item) return scanSays('warn', 'Code not recognised', 'It may be from before a change. Close this and search by name.');
      const {team, person} = item, key = keyOf(team, person);
      const place = grouped() ? teamRef(team) : organisation(team);
      if (isIn(team, person)) return scanSays('warn', person.name, ['Already checked in' + (person.checked_in_at ? ' at ' + timeLabel(person.checked_in_at) : ''), place].filter(Boolean).join(' · '));
      navigator.vibrate?.(60);
      scanSays('', person.name, 'Saving…');
      await arrive([item], true);
      if (scan !== session) return;
      if (pending.get(key)?.queued) return scanSays('warn', person.name, 'No connection. Kept on this page and saved when it is back.');
      if (resolve(key)?.person.checked_in) return scanSays('good', person.name, ['Checked in', place].filter(Boolean).join(' · '), key);
      scanSays('warn', person.name, $('registration-status').textContent || 'Not saved. Try again.');
    } finally { session.saving = false; session.seen = Date.now(); }
  }
  function loadDecoder() {
    // Loaded on first use: many desks never open the camera.
    return decoder ||= new Promise((done, failed) => {
      if (window.jsQR) return done();
      const script = document.createElement('script');
      script.src = '/static/jsqr.js';
      script.onload = done;
      script.onerror = () => { decoder = null; script.remove(); failed(new Error('The scanner could not be loaded. Check the connection and try again.')); };
      document.head.append(script);
    });
  }
  function stopCamera(session) {
    clearTimeout(session?.timer);
    session?.stream?.getTracks().forEach(track => track.stop());
  }
  function closeScanner() {
    if ($('registration-scanner').open) $('registration-scanner').close();
  }
  async function openScanner(facing='environment') {
    if (!state || busy) return;
    stopCamera(scan);
    const session = scan = {facing};
    scanSays('', 'Starting the camera…', '');
    if (!$('registration-scanner').open) $('registration-scanner').showModal();
    try {
      if (!navigator.mediaDevices?.getUserMedia) throw Object.assign(new Error(), {name:'NotFoundError'});
      session.stream = await navigator.mediaDevices.getUserMedia({audio:false, video:{facingMode:{ideal:facing}, width:{ideal:1280}, height:{ideal:720}}});
      if (scan === session) await loadDecoder();
      if (scan !== session) return stopCamera(session);
      const video = $('registration-video');
      video.srcObject = session.stream;
      video.classList.toggle('mirrored', facing === 'user');
      await video.play();
      if (scan !== session) return stopCamera(session);
      scanSays('', 'Ready', 'Hold the code on the guest’s phone in front of the camera.');
      look(session, video, document.createElement('canvas'));
    } catch (error) {
      stopCamera(session);
      if (scan !== session) return;
      scanSays('warn', 'The camera is not available', error.name === 'NotAllowedError' ? 'Allow the camera for this site in the browser, then try again.'
        : ['NotFoundError','NotReadableError','OverconstrainedError'].includes(error.name) ? 'No usable camera was found. Type the code from their phone in the search box instead.' : error.message);
    }
  }
  function look(session, video, canvas) {
    if (scan !== session) return;
    if (video.videoWidth) {
      // Read the square that staff see, at up to 720 points across.
      const side = Math.min(video.videoWidth, video.videoHeight), size = canvas.width = canvas.height = Math.min(720, side);
      const pen = canvas.getContext('2d', {willReadFrequently:true});
      pen.drawImage(video, (video.videoWidth - side) / 2, (video.videoHeight - side) / 2, side, side, 0, 0, size, size);
      const result = window.jsQR(pen.getImageData(0, 0, size, size).data, size, size, {inversionAttempts:'dontInvert'});
      if (result?.data) void scanned(result.data);
    }
    session.timer = setTimeout(look, 120, session, video, canvas);
  }
  $('registration-scan').onclick = () => openScanner();
  $('registration-scan-flip').onclick = () => openScanner(scan?.facing === 'user' ? 'environment' : 'user');
  $('registration-scanner-close').onclick = closeScanner;
  $('registration-scanner').addEventListener('close', () => { stopCamera(scan); scan = null; $('registration-video').srcObject = null; scanSays('', '', ''); });
  document.addEventListener('visibilitychange', () => { if (document.hidden) closeScanner(); });
  $('registration-scan-undo').onclick = async event => {
    const session = scan, item = resolve(event.target.dataset.slot);
    if (!item) return;
    scanSays('', item.person.name, 'Saving…');
    await arrive([item], false);
    if (scan === session) scanSays('warn', item.person.name, resolve(keyOf(item.team, item.person))?.person.checked_in ? 'The check-in was not cleared. Try again.' : 'Check-in cleared.');
  };

  // ── adding and changing people ────────────────────────────────────

  /* One choice per team, the ones that already have people first. */
  function teamChoices(slots) {
    const first = new Map();
    for (const item of slots) if (!first.has(item.team.pair)) first.set(item.team.pair, {...item, open: slots.filter(other => other.team.pair === item.team.pair).length});
    const option = ({team, member, open}) => {
      const names = team.members.filter(person => person.name).map(person => person.name);
      return '<option value="'+keyOf(team, member)+'">'+esc([teamRef(team), organisation(team), names.length ? 'with ' + listNames(names) : '', plural(open, 'place', 'places')].filter(Boolean).join(' · '))+'</option>';
    };
    const all = [...first.values()], started = all.filter(({team}) => team.members.some(person => person.name)), empty = all.filter(item => !started.includes(item));
    return (started.length ? '<optgroup label="Teams with space">'+started.map(option).join('')+'</optgroup>' : '')+(empty.length ? '<optgroup label="New team">'+empty.map(option).join('')+'</optgroup>' : '');
  }
  function edit(action, team, person, typed='') {
    if (!state || busy) return;
    const slots = action === 'swap' ? state.teams.flatMap(other => other.members
      .filter(member => member.name && (other.pair !== team.pair || member.id !== person.id))
      .map(member => ({team: other, member}))) : openSlots().filter(item => action !== 'move' || item.team.pair !== team.pair);
    const quick = action === 'register' && quickWalkIn();
    if (action !== 'correct' && !slots.length && !quick) {
      const message=action==='swap'?'There is no other participant to swap with.':'There are no open slots'+(action==='move'?' in other teams':'')+'. Ask Admin about capacity.';
      status(message);if($('registration-detail').open)$('registration-detail-error').textContent=message;return;
    }
    if($('registration-detail').open)$('registration-detail').close();
    editor = {action, team, person, revision: state.revision};
    const form = $('registration-form');
    form.reset();
    $('registration-edit-title').textContent = {register:'Add a walk-in',correct:'Correct participant name',move:'Move participant',swap:'Swap participants'}[action];
    $('registration-edit-help').textContent = action === 'move' ? 'Move ' + person.name + '. Check-in follows them. Issue fresh access after the move.'
      : action === 'swap' ? 'Swap ' + person.name + ' with another participant. Issue fresh access for both after the swap.'
      : action === 'correct' ? 'Correct ' + person.name + '’s name. Issue fresh access if the name changes.'
      : quick ? (slots.length || !state.people?.growable ? 'They get the next free place.' : 'Every place is taken, so a new place is added for them.')
      : 'They join the team you choose.';
    $('registration-edit-error').textContent = '';
    editor.quick = quick;
    $('registration-slot-field').hidden = action === 'correct' || quick;
    $('registration-slot-field').firstChild.textContent = action === 'swap' ? 'Swap with' : 'Team';
    $('registration-company-field').firstChild.textContent = 'Organisation (optional)';
    $('registration-name-field').hidden = ['move','swap'].includes(action);
    $('registration-company-field').hidden = ['correct','swap'].includes(action);
    $('registration-checkin-field').hidden = action !== 'register';
    form.elements.participant.required = ['register','correct'].includes(action);
    form.elements.participant.value = action === 'correct' ? person.name : typed;
    form.elements.checked_in.checked = action === 'register';
    form.querySelector('[type=submit]').textContent = action === 'register' ? 'Add' : 'Save';
    form.elements.slot.innerHTML = action === 'swap' ? slots.sort((a, b) => byName({team:a.team,person:a.member},{team:b.team,person:b.member})).map(({team:other,member}) => '<option value="'+keyOf(other, member)+'">'+
      esc(member.name + ' · ' + teamRef(other))+'</option>').join('') : teamChoices(slots);
    lookalikes();
    $('registration-edit').showModal();
  }
  /* While a walk-in's name is typed, show who is already on the list. */
  function lookalikes() {
    const form = $('registration-form'), name = form.elements.participant.value.trim();
    const matches = editor?.action !== 'register' || name.length < 3 ? [] : everyone().map(item => ({...item, score: score({team:{pair:0,partner:''},person:item.person}, name)}))
      .filter(item => item.score).sort((a, b) => b.score - a.score || byName(a, b)).slice(0, 3);
    draw($('registration-lookalikes'), matches.length ? '<p class="small mut">Already on the list?</p><ul class="registration-rows">'+matches.map(({team, person}) => '<li><span><strong>'+esc(person.name)+'</strong><span>'+
      esc([organisation(team), grouped() ? 'Team '+team.pair : '', isIn(team, person) ? 'already here' : ''].filter(Boolean).join(' · '))+'</span></span>'+
      control(team, person, isIn(team, person) ? 'details' : 'checkin', isIn(team, person) ? 'Details' : 'Check in', 'ghost')+'</li>').join('')+'</ul>' : '');
    const same = matches.some(({person}) => words(person.name).join(' ') === words(name).join(' '));
    $('registration-same-name').hidden = !same;
    form.elements.same_name.required = same;
    if (!same) form.elements.same_name.checked = false;
  }
  $('registration-form').elements.participant.oninput = lookalikes;
  // Naming an organisation that already has a team with space picks that team.
  $('registration-form').elements.company.oninput = event => {
    if (editor?.action !== 'register' || editor.quick) return;
    const typed = words(event.target.value).join(' ');
    const match = typed.length > 1 && openSlots().find(({team}) => team.members.some(person => person.name) && words(organisation(team)).join(' ').startsWith(typed));
    if (match) $('registration-form').elements.slot.value = keyOf(match.team, match.member);
  };

  $('registration-form').onsubmit = async event => {
    event.preventDefault();
    const draft = editor;
    if (!draft) return;
    const form = event.currentTarget;
    const [pair, member] = form.elements.slot.value.split(':').map(Number);
    const body = {action: draft.action};
    if (draft.action === 'register') Object.assign(body, draft.quick ? {action: 'walk_in'} : {pair, member}, {name: form.elements.participant.value,
      company: form.elements.company.value, checked_in: form.elements.checked_in.checked}, form.elements.same_name.checked ? {same_name: true} : {});
    else {
      Object.assign(body, {pair: draft.team.pair, member: draft.person.id});
      if (['move','swap'].includes(draft.action)) Object.assign(body, {to_pair: pair, to_member: member, company: form.elements.company.value});
      else body.name = form.elements.participant.value;
    }
    if (await change(body, $('registration-edit-error')) && $('registration-edit').open) $('registration-edit').close();
  };

  // ── controls ──────────────────────────────────────────────────────

  function actionClick(event) {
    const button=event.target.closest('[data-action]');
    if(!button || !state || busy)return;
    const action=button.dataset.action, key=button.dataset.slot;
    if(action==='checkin-team'){
      const team=state.teams.find(item=>item.pair===Number(key.split(':')[0]));
      if(team)arrive(waitingMates(team).map(person=>({team,person})),true);
      return;
    }
    const item=resolve(key);if(!item)return;
    const {team,person}=item;
    if(action==='cancel'){if(pending.get(key)?.queued){pending.delete(key);if(!queueStatus())status('');render();}return;}
    if(action==='details'){if($('registration-edit').open)$('registration-edit').close();selected=key;renderDetail();if(!$('registration-detail').open)$('registration-detail').showModal();return;}
    if(['correct','move','swap'].includes(action))return edit(action,team,person);
    if(action==='undo')return arrive([item],false);
    if(action==='checkin'){
      if(person.checked_in && !confirm('Undo check-in for '+person.name+'? Only do this if their arrival was recorded by mistake.'))return;
      if($('registration-edit').open)$('registration-edit').close();
      return arrive([item],!person.checked_in);
    }
    if(['reset','revoke'].includes(action) && !confirm((action==='reset'?'Reset password for ':'Revoke access for ')+person.name+'? Their current password and sessions will stop working.'))return;
    change({action,pair:team.pair,member:person.id,...(action==='qr'?{name:person.name}:{})},$('registration-detail').open?$('registration-detail-error'):null);
  }
  for(const id of ['registration-list','registration-team','registration-detail-content','registration-receipt-actions','registration-lookalikes','registration-recent'])$(id).addEventListener('click',actionClick);
  function show(next, query='') {
    filter=next;shown=PAGE_SIZE;cursor=null;$('registration-search').value=query;
    if(state)render();
  }
  $('registration-list').addEventListener('click',event=>{
    if(!state)return;
    if(event.target.closest('[data-more]')){shown+=PAGE_SIZE*2;render();}
    else if(event.target.closest('[data-everyone]'))show('all',$('registration-search').value);
    else if(event.target.closest('[data-add-typed]'))edit('register',null,null,$('registration-search').value.trim());
  });
  $('registration-filter').onclick=event=>{const button=event.target.closest('[data-filter]');if(!button||!state)return;show(button.dataset.filter,$('registration-search').value);$('registration-filter').querySelector('[data-filter="'+filter+'"]')?.focus();};
  $('registration-attention').onclick=event=>{
    const button=event.target.closest('button');if(!button||!state)return;
    if(button.dataset.find)show('all',button.dataset.find);else show(button.dataset.filter);
    $('registration-list').scrollIntoView?.({block:'nearest'});
  };
  $('registration-search').oninput=()=>{shown=PAGE_SIZE;cursor=null;if(receipt){receipt=null;renderReceipt();}if(state)renderList(everyone());};
  $('registration-search').onkeydown=event=>{
    if(!state || event.isComposing)return;
    const {rows,query,similar}=found();
    if(event.key==='Escape' && event.target.value){event.preventDefault();show('all');}
    else if(['ArrowDown','ArrowUp'].includes(event.key) && rows.length){
      event.preventDefault();
      const keys=rows.slice(0,shown).map(item=>keyOf(item.team,item.person)),at=keys.indexOf(cursor);
      cursor=keys[event.key==='ArrowDown'?Math.min(at+1,keys.length-1):Math.max(at-1,0)];
      renderList(everyone());$('registration-list').querySelector('.chosen')?.scrollIntoView?.({block:'nearest'});
      const item=resolve(cursor);$('registration-count').textContent=item.person.name+', '+stateLine(item.team,item.person);
    } else if(event.key==='Enter'){
      event.preventDefault();
      if(!query && !cursor)return;
      // Enter only acts when there is no doubt about who is meant.
      const waiting=rows.filter(({team,person})=>!isIn(team,person));
      const item=cursor?resolve(cursor):!similar && waiting.length===1 && rows.length===1?waiting[0]:null;
      if(item && !isIn(item.team,item.person))arrive([item],true,true);
      else if(item || rows.length && !waiting.length)status((item || rows[0]).person.name+(rows.length>1 && !item?' and the others are':' is')+' already checked in.',true);
      else if(rows.length)status(similar?'Check the spelling, then choose the person with the arrow keys.':plural(rows.length,'person matches','people match')+'. Type more, or choose with the arrow keys.',true);
      else status('Nobody matches “'+query+'”.',true);
    }
  };
  document.addEventListener('keydown',event=>{
    if(event.key!=='/' || !state || event.ctrlKey || event.metaKey || event.altKey || $('registration-workspace').hidden || document.querySelector('dialog[open]') || event.target.closest?.('input,textarea,select'))return;
    event.preventDefault();$('registration-search').focus();$('registration-search').select();
  });
  $('registration-detail-close').onclick=()=>$('registration-detail').close();
  $('registration-detail').addEventListener('close',()=>{selected=null;});
  $('registration-next').onclick=()=>{receipt=null;renderReceipt();show(filter);$('registration-search').focus();};
  try { $('registration-auto-qr').checked = localStorage.getItem(AUTO_QR) === '1'; } catch { /* private browsing */ }
  $('registration-auto-qr').onchange=event=>{try{localStorage.setItem(AUTO_QR,event.target.checked?'1':'0');}catch{ /* private browsing */ }};
  function destination(desk){
    history.replaceState(null,'',desk?'#help':'#checkin');
    $('registration-workspace').hidden=desk;$('registration-desk').hidden=!desk;
    $('registration-checkin-tab').setAttribute('aria-pressed',String(!desk));$('registration-desk-tab').setAttribute('aria-pressed',String(desk));
    window.scrollTo(0,0);
  }
  $('registration-checkin-tab').onclick=()=>destination(false);
  $('registration-desk-tab').onclick=()=>destination(true);
  // The help inbox draws itself; the tab only shows how many requests are open.
  new MutationObserver(()=>{
    const count=$('registration-operations').querySelectorAll('[data-request]').length,badge=$('registration-help-count');
    if(badge.textContent===String(count || ''))return;
    badge.textContent=count || '';badge.hidden=!count;badge.setAttribute('aria-label',plural(count,'open request','open requests'));
  }).observe($('registration-operations'),{childList:true,subtree:true});
  $('registration-copy-link').onclick = async () => {
    if (!handoff?.link) return;
    try { await navigator.clipboard.writeText(handoff.link); $('registration-copy-status').textContent = 'Link copied.'; }
    catch { $('registration-copy-status').textContent = 'Use the QR on the participant’s phone.'; }
  };
  setInterval(() => {
    if (handoff?.expires_at && handoff.expires_at <= Date.now() / 1000 && $('registration-signed-in').hidden) {
      $('registration-qr').removeAttribute('src');
      $('registration-copy-link').disabled = true;
      $('registration-expiry').textContent = 'Expired. Close this card and generate a fresh QR.';
      handoff.link = '';
    }
  }, 1000);
  setInterval(watchSignIn, 3000);
  $('registration-access').addEventListener('close', clearAccess);
  $('registration-edit').addEventListener('close', () => { editor = null; });
  $('registration-edit-close').onclick = () => $('registration-edit').close();
  $('registration-access-close').onclick = () => $('registration-access').close();
  $('add-participant').onclick = () => edit('register', null, null, state && !found().rows.length && !/^\d+$/.test($('registration-search').value.trim()) ? $('registration-search').value.trim() : '');
  $('refresh-registration').onclick = () => refresh();
  setInterval(()=>{if(!document.hidden && state && !busy && !pending.size && $('registration-report').hidden && !document.querySelector('dialog[open]:not(#registration-scanner)'))refresh();},10000);
  setInterval(flush,5000);
  window.addEventListener('online',flush);
  window.addEventListener('beforeunload',event=>{if(pending.size)event.preventDefault();});
  EM.profile.mount({onEnd:clear});
  refresh();
  destination(location.hash==='#help');
})();
