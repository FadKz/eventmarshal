#!/usr/bin/env node
/*
  Regenerate the product screenshots used by the public website (website/screens/).

  It starts a throwaway EventMarshal on localhost with a temporary data folder,
  fills it with a made-up event ("Harbour Makers Day", fictional names), drives
  the real screens with Playwright and writes WebP images. Nothing here touches a
  real event, and the temporary data is deleted afterwards.

    PLAYWRIGHT_MODULE=/path/to/playwright node tools/website-screens.cjs

  Needs the Python requirements (agent-requirements.txt) and Playwright with
  Chromium. Only images made by this script may be committed under
  website/screens/ (see AGENTS.md).
*/
const assert = require('node:assert/strict');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const crypto = require('node:crypto');
const {spawn} = require('node:child_process');
const {chromium} = require(process.env.PLAYWRIGHT_MODULE || 'playwright');

const root = path.resolve(__dirname, '..');
const out = path.join(root, 'website', 'screens');
const port = Number(process.env.EVENTMARSHAL_SCREENS_PORT || 8794);
const origin = 'http://localhost:' + port;
const ADMIN = 'Screens-Admin-Pass9!';

// Run the server and the browser in a time zone where it is mid-afternoon, so
// clocks on screen match an event that is under way.
const utcHour = new Date().getUTCHours();
let offset = ((14 - utcHour + 36) % 24) - 12;                 // -12..11
const timeZone = offset === 0 ? 'Etc/UTC' : 'Etc/GMT' + (offset > 0 ? '-' : '+') + Math.abs(offset);

const AGENDA = [
  ['09:30', 'Registration and coffee', 30, 'Event team', ['Collect your badge at the desk.', 'Grab a coffee and find a seat.', 'We start at 10:00.']],
  ['10:00', 'Opening keynote', 40, 'Host', ['Phones on silent, please.', 'Questions go to the audience board.']],
  ['10:40', 'Panel: building in public', 45, 'Panel', ['Send your questions from your phone.']],
  ['11:25', 'Coffee break', 20, 'Event team', ['Back in the main hall at 11:45.']],
  ['11:45', 'Workshops', 75, 'Workshop leads', ['Your room is on your phone, under Today.']],
  ['13:00', 'Lunch', 60, 'Event team', ['Lunch is served on the terrace.']],
  ['14:00', 'Audience quiz · Round 2', 30, 'Host', ['Answer on your phone. Fastest correct answers win.']],
  ['14:30', 'Coffee break', 20, 'Event team', ['Pitches start at 14:50.']],
  ['14:50', 'Pitches · Track A', 70, 'Judges', ['Five teams, five minutes each.']],
  ['16:00', 'Awards and closing', 30, 'Host', ['Stay for the winners and a group photo.']],
];
const TEAMS = [['Maya Okafor', 'Leo Brandt'], ['Priya Raman', 'Tom Becker'], ['Amira Haddad', 'Jonas Lind'], ['Sofia Marino', 'Kenji Sato'],
  ['Nora Vance', 'Ravi Mehta'], ['Elif Demir', 'Oscar Hale'], ['Zara Quinn', 'Felix Ward'], ['Ines Duarte', 'Sam Cole']];
const HELP = [[2, 1, 'access', 'My laptop will not sign in to the event page.'],
  [3, 1, 'event', 'Which room is the design workshop in?'],
  [5, 2, 'arrival', 'My teammate is stuck in traffic. Can we start later?']];

function prepareData() {
  const data = fs.mkdtempSync(path.join(os.tmpdir(), 'eventmarshal-screens-'));
  const secrets = path.join(data, 'secrets');
  fs.mkdirSync(secrets, {mode: 0o700});
  for (const [key, value] of Object.entries({EVENTMARSHAL_PASSWORD: ADMIN, EVENTMARSHAL_GUEST_PASSWORD: 'Screens-Guest-Pass9!',
    EVENTMARSHAL_DESK_PIN: '861903', EVENTMARSHAL_SESSION_SECRET: crypto.randomBytes(16).toString('hex'),
    EVENTMARSHAL_VIEW_KEY: crypto.randomBytes(8).toString('hex')})) {
    fs.writeFileSync(path.join(secrets, key), value, {mode: 0o600});
  }
  const content = JSON.parse(fs.readFileSync(path.join(root, 'content.json'), 'utf8'));
  Object.assign(content.event, {name: 'Harbour Makers Day', headline: 'A day of talks, a live quiz and pitches.',
    date: 'Saturday 14 March', time: '09:30 to 17:30', venue: 'Main hall, Pier 4',
    goal: 'Meet, learn and back the best new idea.', who: 'Makers, founders and friends.'});
  content.agenda = AGENDA.map(([time, title, min, who, steps]) => ({time, title, line: steps[0], min, who, do: steps, scene: 'info'}));
  fs.writeFileSync(path.join(data, 'content.json'), JSON.stringify(content, null, 1));
  return {data, secrets};
}

function client() {
  const headers = {'Content-Type': 'application/json'};
  return async (route, body) => {
    const response = await fetch(origin + route, {method: body ? 'POST' : 'GET', headers, body: body ? JSON.stringify(body) : undefined});
    const text = await response.text();
    assert(response.ok, route + ' ' + response.status + ' ' + text);
    for (const key of ['X-Access-Context', 'X-Event-Context']) if (response.headers.get(key)) headers[key] = response.headers.get(key);
    const cookie = response.headers.getSetCookie().find(value => value.startsWith('pp_access='));
    if (cookie) headers.Cookie = cookie.split(';')[0];
    return JSON.parse(text);
  };
}

async function seed() {
  const admin = client();
  await admin('/api/access/login', {role: 'admin', password: ADMIN});
  await admin('/api/desk/roster', {rows: TEAMS.map((members, index) => ({pair: index + 1, partner: '',
    members: members.map((name, slot) => ({id: slot + 1, name, coach: 0}))}))});
  const passwords = {};
  for (const [pair, member] of [[1, 1], ...HELP.map(([p, m]) => [p, m])]) {
    passwords[pair + ':' + member] = 'Screens-P' + pair + member + '-Pass9!';
    await admin('/api/admin/credentials', {action: 'create', role: 'participant', label: 'Participant',
      password: passwords[pair + ':' + member], pair, member});
  }
  for (const [pair, member, category, message] of HELP) {
    const participant = client();
    await participant('/api/access/login', {password: passwords[pair + ':' + member]});
    await participant('/api/participant/help', {action: 'request_help', category, message, request_id: crypto.randomUUID()});
  }
  return passwords['1:1'];
}

async function signedIn(browser, options, body) {
  const context = await browser.newContext({deviceScaleFactor: 2, timezoneId: timeZone, colorScheme: 'dark', ...options});
  const response = await context.request.post(origin + '/api/access/login', {data: body});
  assert(response.ok(), 'sign-in failed');
  await context.addCookies((await context.cookies()).map(cookie => ({...cookie, secure: false})));
  return context;
}

// The build stamp is a support aid, not part of the product view. The participant
// "Last updated" line formats the server clock in UTC, which would not match the
// afternoon time zone used here, so it is hidden too.
const HIDE = '#ppver{display:none!important}';
const shot = (page, extra = '') => page.screenshot({style: HIDE + extra});

async function toWebp(browser, png, file) {
  const page = await browser.newPage();
  const data = await page.evaluate(async source => {
    const image = new Image();
    image.src = source;
    await image.decode();
    const canvas = document.createElement('canvas');
    canvas.width = image.naturalWidth; canvas.height = image.naturalHeight;
    canvas.getContext('2d').drawImage(image, 0, 0);
    return canvas.toDataURL('image/webp', 0.86);
  }, 'data:image/png;base64,' + png.toString('base64'));
  await page.close();
  assert(data.startsWith('data:image/webp'), 'this browser cannot encode WebP');
  fs.writeFileSync(path.join(out, file), Buffer.from(data.split(',')[1], 'base64'));
  console.log('wrote website/screens/' + file);
}

(async () => {
  const {data, secrets} = prepareData();
  const app = spawn(process.env.EVENTMARSHAL_TEST_PYTHON || 'python3', ['server.py', '--host', '127.0.0.1', '--port', String(port), '--mode', 'self'], {
    cwd: root, stdio: ['ignore', 'ignore', 'inherit'],
    env: {...process.env, EVENTMARSHAL_DATA: data, EVENTMARSHAL_SECRETS_DIR: secrets, EVENTMARSHAL_HOSTED: '1',
      EVENTMARSHAL_PUBLIC_URL: origin, EVENTMARSHAL_GATEWAY_ENABLED: '0', EVENTMARSHAL_SMTP_ENABLED: '0',
      EVENTMARSHAL_ASSISTANT_ENABLED: '0', TZ: timeZone}});
  const browser = await chromium.launch();
  try {
    let up = false;
    for (let i = 0; i < 150 && !up && app.exitCode === null; i++) {
      up = await fetch(origin + '/healthz').then(r => r.ok).catch(() => false);
      if (!up) await new Promise(resolve => setTimeout(resolve, 100));
    }
    assert(up, 'EventMarshal did not start');
    const participantPassword = await seed();
    fs.mkdirSync(out, {recursive: true});
    const errors = [];

    // Event Operations: run of show, moved on to the afternoon quiz.
    const staff = await signedIn(browser, {viewport: {width: 1440, height: 900}}, {role: 'admin', password: ADMIN});
    const desk = await staff.newPage();
    desk.on('pageerror', error => errors.push(error.message));
    await desk.goto(origin + '/home');
    await desk.locator('#home-dashboards a[href="/organizer"]').click();
    await desk.locator('#nav [data-t=display]').click();
    const next = desk.getByRole('button', {name: /Next cue/}).first();
    await next.waitFor({state: 'visible'});
    for (let i = 0; i < 6; i++) { await next.click(); await desk.waitForTimeout(600); }
    await desk.waitForTimeout(2500);   // let the "Display updated" notice clear and the preview settle
    await toWebp(browser, await shot(desk), 'run-of-show.webp');
    const presenter = await desk.evaluate(() => [...document.querySelectorAll('a')].find(a => /Open presenter screen/.test(a.textContent))?.href);
    assert(presenter, 'presenter link not found');

    // Help inbox on a staff tablet.
    await desk.setViewportSize({width: 1180, height: 820});
    await desk.locator('#nav [data-t=attendees]').click();
    await desk.getByText('My laptop will not sign in').waitFor({state: 'visible'});
    await desk.waitForTimeout(800);
    await toWebp(browser, await shot(desk), 'help-inbox.webp');

    // Hall display, as the room sees it (no sign-in, presenter link only).
    const room = await browser.newContext({viewport: {width: 1600, height: 900}, deviceScaleFactor: 1.5, timezoneId: timeZone});
    const hall = await room.newPage();
    hall.on('pageerror', error => errors.push(error.message));
    await hall.goto(presenter);
    await hall.getByText('Audience quiz', {exact: false}).first().waitFor({state: 'visible'});
    await hall.waitForTimeout(2500);
    await toWebp(browser, await shot(hall), 'hall-display.webp');

    // Participant phone, Today tab.
    const phoneContext = await signedIn(browser, {viewport: {width: 390, height: 844}, isMobile: true, hasTouch: true, deviceScaleFactor: 3},
      {password: participantPassword});
    const phone = await phoneContext.newPage();
    phone.on('pageerror', error => errors.push(error.message));
    await phone.goto(origin + '/participant');
    await phone.getByText('Audience quiz', {exact: false}).first().waitFor({state: 'visible'});
    await phone.waitForTimeout(1500);
    await toWebp(browser, await shot(phone, '#last-updated{visibility:hidden}'), 'participant-today.webp');

    assert.deepEqual(errors, [], 'browser errors while capturing');
  } finally {
    await browser.close();
    app.kill();
    await new Promise(resolve => app.exitCode === null ? app.once('exit', resolve) : resolve());
    fs.rmSync(data, {recursive: true, force: true});
  }
})().catch(error => { console.error(error); process.exitCode = 1; });
