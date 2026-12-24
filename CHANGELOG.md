# Changelog

## Unreleased

- One AI connection for every AI feature (docs/AI-CONNECTION.md): an OpenAI-compatible address,
  an optional API key and a model, on this computer, through a gateway or at a provider. Set it
  in the new Admin › AI page, which finds the models and tests the connection, or with
  `EVENTMARSHAL_AI_BASE_URL`, `EVENTMARSHAL_AI_MODEL` and `EVENTMARSHAL_AI_API_KEY`.
  - Judge feedback, question drafts, the screen designer and the Event Assistant all use it,
    each with its own switch. The assistant no longer needs a separate job service.
  - Local kits can use AI too, and plain `http://` works for servers on this computer or a
    private network.
  - Upgrading: `EVENTMARSHAL_GATEWAY_ENABLED=1` is no longer needed, and `0` now turns off every AI
    feature. With an address set, features are on unless their own variable is `0`.
    `TM_LLM_GATEWAY_URL` and `TM_LLM_GATEWAY_KEY` keep working.
- Check-in codes: until they are checked in, participants see a personal QR code on their
  Today page. The Registration Desk scans one phone after another with the device's camera
  (Scan), a USB scanner, or the typed code. The code only identifies the person: it cannot
  sign anyone in and stops matching if their place changes hands. Only the Registration Desk
  page may ask for the camera, and pictures are read on the device and never sent. The QR
  reader is jsQR 1.4.0 (docs/licenses/jsQR.txt).
- Quiz and poll questions fill the hall screen, with a large countdown and the choices in
  view while a question is open. The answer, its explanation and the result bars appear
  only after the reveal. It follows the event's screen design, light or dark.
- Pages load much faster on PostgreSQL and Supabase. A query now takes one network round
  trip instead of four, a GET request reads the event settings, the roster and the
  signed-in account once instead of dozens of times, and page views no longer wait for the
  activity-log clean-up. Sign-in and permission checks are unchanged.
- Browsers keep the shared scripts and styles until the next release instead of
  downloading them on every page. Pages ask for them with a version in the address.
- Room screen: thirteen more templates (nine of them light), five arrangements (side by side,
  centred, poster, colour panel, tiles), three more graphic styles (stickers, line drawings,
  patterns), eight more backdrops and three more typefaces. Light designs keep text at
  4.5:1 contrast, and a logo made for dark pages gets a dark plate.
- The Registration Desk is one check-in screen built around search
  (docs/REGISTRATION-WORKFLOW.md):
  - Type part of a name and press Enter to check in. Small spelling mistakes still find the
    person, and Enter never acts when there is any doubt about who is meant.
  - A team can be checked in together, the receipt says where to send people and who is
    still missing, and a side list shows incomplete teams and people who have not signed in.
  - Two desks no longer block each other: a check-in, sign-in QR or walk-in depends only on
    that person, not on the whole list being unchanged.
  - Check-ins made while the connection is down are kept on the page and saved when it is back.
  - Adding a walk-in shows people already on the list, asks before adding the same name twice
    and suggests teams that need someone.
  - The sign-in QR card says when the phone has signed in, and can open after each check-in.
- Export PDF is readable again (it printed white text on white) and uses the event's time zone.
- Welcome screens: Home lists your dashboards correctly again (the rows had broken apart),
  puts them first, shows what is on now and next, and folds passkey and password settings
  under Sign-in options. Sign-in greets people with the event's name, date and venue, which
  /register already shows publicly, and can show the typed password. Invite, QR and
  registration pages are one centered card, and a link that no longer works says so and
  offers sign-in.
- Screen design (docs/SCREEN-DESIGN.md): the room screen has eight templates, editable
  colours, type, backdrops and motion, and an illustrated graphic and layout for every
  agenda section. Organizers preview the real screen, keep a draft and publish it, and can
  undo the last publish. "Design it for me" proposes a whole look, using a model when
  `EVENTMARSHAL_DESIGN_AI_ENABLED=1` and a gateway is configured. Agents can read the design
  with `display.design` and leave a draft with `display.design_draft`, never publish.
- Event logo: Admin uploads it in Event basics and it replaces the EventMarshal mark on every
  page and on the room screen. Without a logo the room screen shows the event name.
- The room screen no longer shows an empty quiz leaderboard.
- Engagement is one area with Prepare, Run and Results tabs. With
  `EVENTMARSHAL_ENGAGEMENT_V2` on, it replaces the Quiz and Audience questions entries in
  the organizer's sidebar; their earlier results open from Results.
- New question editor: tick the correct answer, add per-question time, see the phone as you
  type, and get warnings such as a question that takes longer to read than its time.
- Autopilot sends a quiz or poll by itself, now or at a set time, and can be paused, skipped
  or taken over. It runs on the server's clock and needs no open browser. Manual sending
  stays the default. New agent actions `start_autopilot`, `skip_question`, `stop_autopilot`.
- Import questions from a pasted list, CSV or text file. Where AI drafting is enabled, it can
  also find the questions in a transcript or propose new ones, for review before saving.
- An attendee's open question stays on screen when it closes, so they see the answer.
- Go Live no longer removes people who registered themselves in Live unless an Admin
  chooses to. While there are any, the preview is blocked until the Admin ticks "Discard"
  (after downloading the registrations); the choice is part of the confirmed plan and audit.
- Simple self-registration (docs/SELF-REGISTRATION.md). There is a public form at /register
  with an optional limit, up to five short questions and consent text. Admin manages it
  in People & access › Self-registration and can download a CSV.
  - People confirm by an emailed one-time link. Confirming takes their place on the roster,
    creates participant access with their email and signs them in; later they sign in by email.
  - It needs a hosted event with mail, in Live data.
  - The form never reveals whether an address is already registered.
- The participant Today card is about the person when the event has no teams, and the
  Final card stays hidden while Judging is off.
- People first: teams are now an optional group. An event uses teams while Judging is on or
  teams have more than one person; otherwise the roster is a plain list of people with an
  optional organisation, and the Registration Desk, help queue and role assignments name
  the person without a team. With Judging off, a walk-in takes the next free place and the
  event grows by one place when it is full, so Registration no longer has to ask Admin for
  capacity. New agent resource `people.list` and command `people.walk_in`. Help requests
  have no judging topic while Judging is off.
- Adding places for walk-ins only appends empty places: clocks and existing assignments are
  untouched, the change is audited, and the places are taken back if the save that needed
  them fails. Admin's roster save is refused when the roster changed meanwhile, so a stale
  table can't erase a walk-in. Staff help cards show topic labels, not raw keys.
- Participant "event time" stamps use the event's time zone from Event basics, not UTC.
- The staff sidebar's background now runs the full height of long pages.
- The participant phone's My event and More screens are grouped lists with colored icon
  tiles, desk notes carry the megaphone tile, and the agenda uses neutral times with a blue
  current row, matching the approved mockup.
- The participant app's tabs are now Today, Agenda, My event and More. My event holds
  the cards for what this event uses: My pitch and Customer nominations when Judging
  is on, My results when Judging or the quiz is on, and Guides & references. More
  holds Messages and Updates & notifications. With Judging off, Today leaves out the
  station, round and customer brief.
- Admin has an Event basics section: event name, dates, venue, time zone, event type
  (Pitch competition or General event) and the Judging, Quiz and Audience engagement
  switches, with the reason a switch is locked and the agenda items that would need
  another scene. Admin Today starts with Event basics and leaves out judge access,
  scoring and round sheets when Judging is off.
- Events now have an event record: name, start and end dates, venue, time zone, a
  template (Pitch competition or General event) and three module switches: Judging,
  Quiz and Audience engagement. Admins read and save it at `/api/admin/event`; agents
  use `event.record` and `event.update`. Installs that never saved one read as a Pitch
  competition with every module on, so nothing changes until an Admin edits it.
  A module that is off refuses its routes and agent commands, its dashboards are not
  offered (grants are kept), and it drops out of the room screen: with Judging off
  there are no scores, stations, podium or Final, judging scenes show as information,
  zero judges is allowed and readiness stops asking for judges. Turning Judging off is
  refused while Live has score sheets, a started Final or running pitch clocks. The
  General event template can replace the agenda with a starter agenda; the previous one
  stays in content history. See `docs/EVENT-SETUP.md`.
- Sign-in and guest pages match the rest of the app: full-width passkey and email
  buttons, a plain "Sign in" link in the navigation bar, a green "Live programme" pill
  and a megaphone tile for desk notes on the guest page.
- Desk tools, the quiz and audience question desks, Judging Operations and the judge
  scorecard follow the same visual layer: borderless groups with rows on the secondary
  fill, iOS segmented controls for section switchers, a green "Current cue" pill and a
  blue current row in Run of show, one blue tint for primary buttons, and round
  checkmarks with quieter cards for scoring criteria.
- The web app follows Apple's Human Interface Guidelines in its dark appearance: system
  colors (black grouped background, #1c1c1e groups, one blue tint for everything you can
  press, green, orange and red only for status), the system font with the HIG type ramp,
  capsule filled buttons with tinted and gray secondary styles, borderless grouped cards,
  a translucent navigation bar and participant tab bar, iOS-style segmented controls, and
  sentence-case section labels instead of uppercase eyebrows. Gradient hero panels are
  now plain groups. The Live hall display keeps its own stage styling.
- Signed-in screens now share the landing page's product look through a new component
  layer (`static/ui.css`): compact 15px staff type, sidebars with colored icon tiles,
  grouped inset lists with chevrons, an "On air"-style current cue pill, readiness stat
  tiles with progress bars, a single grouped tools list on Admin, Registration and Scoring,
  and phone screens with megaphone desk notes and list-style checklists.
- The passkey button on the sign-in pages and the invite `/welcome` page work again.
  `passkeys.js` and `welcome.js` were missing from the server's list of public files, so
  they returned 404. A test now checks that every `/static/` file a page or script loads
  is served.
- KevenOS is now EventMarshal (briefly RoomMarshal), everywhere. Every page, email, notification, API and MCP
  title, document, logo and the website use the new name, with a new E signal mark and
  regenerated PNG exports and app icon. The website moves to `eventmarshal.hostme.fyi`.
  Settings are now `EVENTMARSHAL_*` (the `KEVENOS_*` names are no longer read), the
  Docker volume is `eventmarshal_data`, the event database and user are `eventmarshal`,
  schema prefixes, browser storage keys, the agent token audience, the MCP server name
  and `eventmarshal://` resource URIs, image tags, release archives and exported file
  names all use `eventmarshal`. Existing installs must rename their settings and start
  with fresh data. The repository is `FadKz/eventmarshal`, and the demo runs at
  `demo-eventmarshal.hostme.fyi` from the `eventmarshal-demo` Vercel project.
- Admin account changes now answer only after they are saved, so another instance
  serving the next request always sees them.
- Vercel event mode: `EVENTMARSHAL_VERCEL_MODE=event` runs a real event from the same
  Vercel image. It requires its own `https://` domain in `EVENTMARSHAL_PUBLIC_URL` and a
  PostgreSQL or Supabase database, keeps Live across cold starts, has no role-named
  passwords, passes mail (`smtp` transport) and single sign-on secrets through, and
  builds Production only. It requires `EVENTMARSHAL_ADMIN_EMAIL`, and the demo refuses to
  start with real-event settings, so a forgotten mode fails instead of running a demo.
  Setup steps for people and agents are in `docs/VERCEL-EVENT.md`.
  `tools/qualify_postgres.py` now runs the demo's data in event mode and checks that
  demo logins are refused and that the event stays Live after a cold start.
- Role-named demo logins left in a database are turned off, with their sessions, at
  any start without `EVENTMARSHAL_DEMO_ROLE_PASSWORDS=1`.
- The Vercel demo now binds passkeys to a stable address: `EVENTMARSHAL_PUBLIC_URL` when
  set, otherwise Vercel's production domain, never the per-deployment `VERCEL_URL`.

- CI now also runs `tools/qualify_auth.py`. It starts two processes on one PostgreSQL
  database and checks, from one process to the other, the first-Admin setup link,
  passkeys, invites, email codes, shared sign-in limits and recovery re-arm. A unit test
  now fails when a server module is missing from the container images' file lists.
  `docs/SELF-HOSTING.md` gains a sign-in setup order, and `docs/VERCEL-DEMO.md` says
  which sign-in methods the demo leaves off.
- Sign-in hardening after a review of the whole sign-in system:
  - With the Admin passkey requirement on, the `EVENTMARSHAL_PASSWORD` owner sign-in opens
    Admin only until some Admin has a passkey.
  - On a named install, setup is complete as soon as any Admin saves a passkey.
  - Pending invites and email codes stop working when an account becomes Admin or its
    Admin saves a passkey.
  - Removing a passkey or unlinking single sign-on on Home signs out the account's other
    sessions.
  - Linking two accounts no longer moves single sign-on links onto an account that holds
    Admin or has a passkey.
  - A setup code is never written to the log; if the setup email fails, the link is
    withdrawn.
  - Password sign-in does the same hashing work whether or not the password exists.
  - Concurrent passkey removals cannot leave an Admin with none.
  - New `EVENTMARSHAL_CLIENT_IP_HEADER` makes sign-in limits count the visitor behind a reverse
    proxy. The event Compose file and the Vercel demo set it to `X-Forwarded-For`.

- Optional single sign-on with Google, Microsoft Entra ID (one tenant) and Authentik
  (OpenID Connect, code flow with PKCE). There is no self-registration: a provider account
  signs in only once it is linked, from Home or on a first sign-in through an email
  address an Admin saved and the provider vouches for. Admin can see and remove links.
  `EVENTMARSHAL_SSO_REQUIRED=1` turns off password and email-code sign-in for staff. Single
  sign-on never replaces the Admin passkey. See `docs/SSO.md`. New dependency: `joserfc`.

- Staff and judge passwords are now a fallback that only the person knows. Admin no
  longer chooses, generates, shows or emails them: creating a staff account gives an
  invite link, Reset becomes **Clear password**, and Show password is gone for staff.
  Staff choose or change their password on Home. Copies of staff passwords that older
  releases kept for Admin to show are deleted at startup (the passwords still work).
  Participant QR codes and passwords, the Guest password and the demo sign-ins are
  unchanged. See `docs/INVITES.md`.

- Name the first Admin with `EVENTMARSHAL_ADMIN_EMAIL` (and `EVENTMARSHAL_ADMIN_NAME`). Until an
  Admin has a passkey, each start prints a 30-minute setup link (emailed with a code
  when mail is configured) that leads to saving a passkey. Naming the first Admin turns
  the Admin passkey requirement on by default.
- Recover Admin access without losing data: set `EVENTMARSHAL_ADMIN_RECOVERY` to a new value
  and redeploy for a fresh setup link. Each value works once.
- In hosted mode with a named first Admin, the `EVENTMARSHAL_PASSWORD` owner sign-in stops
  working once setup is complete, and existing owner sessions end. Older installs and
  the public demo keep it. See `docs/ADMIN-SETUP.md`.

- Invite staff and judges with a one-time link from Admin > People and access. The
  link is emailed when mail is configured and the person has an address, and is
  otherwise shown for Admin to share. Accepting it signs the person in, and they can
  set their own password (stored only as a hash) and add a passkey.
- Sign in with an email code: the sign-in page sends a 6-digit code and a link, valid
  once for 10 minutes, with limits per address and per network address. Admin can set
  each person's email address and remove all of a person's passkeys.
- An email code or invite can add a passkey to an account that already has one (to
  replace a lost device), and the account's address is told. See `docs/INVITES.md`.

- Sign in with a passkey. People add, rename and remove passkeys on Home and use
  "Sign in with a passkey" on the sign-in page. Once an account has a passkey, only
  a passkey sign-in can change its passkeys. `EVENTMARSHAL_ADMIN_PASSKEY_REQUIRED=1`
  limits the Admin dashboard to passkey sessions. Hosted mode only; see
  `docs/PASSKEYS.md`. New dependency: `webauthn`.

- Send email through any SMTP provider: `EVENTMARSHAL_SMTP_TRANSPORT=smtp` with a
  host, port 587 or 2525 (STARTTLS required) or 465 (implicit TLS), and an
  optional login name. Certificates are always verified and the client always
  authenticates. The Unix-socket relay remains the default. See `docs/MAIL.md`.

- Require HTTPS for every device other than the computer running EventMarshal.
  `EVENTMARSHAL_PUBLIC_URL` must be an `https://` address (plain `http://` only for
  localhost), hosted mode refuses to start without one, and a local kit without
  one answers only on localhost. Sign-in QR codes no longer use a private-network
  `http://` address. Venue setups are described in `docs/HTTPS.md`.
- Count sign-in attempts in the shared database so every instance of a hosted
  deployment applies the same limit.
- Add an email address to accounts (set by Admin through the accounts API) and
  shared storage for one-time sign-in challenges and linked sign-in identities,
  ahead of passkeys, email sign-in and SSO. Database schema 15.

- Fix a repeated Start on a running judge clock discarding the time already run.
- Fix sign-in QR codes pointing at a placeholder address when `EVENTMARSHAL_PUBLIC_URL`
  is unset: a local desk on a private network address now uses that address, and
  every other case is declined with instructions instead of issuing an unusable code.
- Fix intermittent failed requests under concurrent load by reading the shared
  workspace selection under the database lock.
- Fix device-alert setup guidance never appearing on iPhone.
- Fix garbled wording in the built-in judge feedback shown when AI is unavailable.
- Fix a malformed judge sheet causing a server error, and one malformed stored
  sheet breaking the Scoring Desk scores view. Invalid sheets and corrections
  are now refused with a message, and a correction for a sheet that no longer
  exists is reported as such.
- Report where an unexpected request failure happened in the server log, without
  request data or the error text, and stop announcing the release and Python
  version in the `Server` header.
- Fix `run.sh` building an image tagged 1.0.0; it now uses the packaged version,
  and the release check also covers `compose.event.yaml`.
- Fix emailed sign-in details pointing at a placeholder address when
  `EVENTMARSHAL_PUBLIC_URL` is unset or incomplete: sharing is declined with
  instructions and nothing is sent.
- Correct the agent guide: how to enable agent access, the HTTP API address and
  how to start the MCP server.
- Fix PostgreSQL and Supabase deployments becoming unresponsive after an admin
  email action: the connection lock is now released when a transaction is begun
  inside an open transaction block.
- Fix timestamps on PostgreSQL and Supabase being rounded to 128-second steps,
  which affected sign-in link expiry, rate limits and audit order. Existing
  databases are converted in place, one table at a time, when the new release
  starts; see `docs/DATABASES.md`.
- Fix the admin activity view failing on PostgreSQL and Supabase.
- Extend the PostgreSQL qualification to cover storage precision, column
  conversion, connection release and the activity view.

## 1.2.0 — 2026-11-19

- Improve cold-start asset delivery and reduce database work for public assets and health checks.
- Add a small-event self-hosted configuration with HTTPS and PostgreSQL. (#25)

## 1.1.1 — 2026-11-18

- Fix managed Vercel cold starts by avoiding global workspace and demo-access
  locks when the shared rehearsal state is already current, preventing the
  public site from stalling on an `initializing` response. (#23)

## 1.1.0 — 2026-11-18

- Add selectable SQLite, PostgreSQL and Supabase storage backends while keeping
  SQLite as the zero-configuration default.
- Keep Live and Rehearsal isolated in provider-neutral database schemas and
  persist editable content and history in the shared server database.
- Serialize schema setup, demo seeding and workspace changes across processes;
  add a two-process PostgreSQL qualification to CI.
- Stabilize scaled Vercel sessions and event context to prevent Safari reload
  loops caused by instance-local state.
- Add synthetic role-named demo passwords for Admin, Organizer, Scoring,
  Registration, Judge, Participant and Guest.

## 1.0.1 — 2026-11-18

- Upgrade the supported runtime baseline to Python 3.15 and Node.js 26 LTS.
- Upgrade the Nginx, React tooling, Remotion, TypeScript, esbuild, jsdom,
  HTTPX2 and Web Push dependency stack to current releases.
- Add CI type-checking, deterministic bundle verification and dependency audits
  for the live-display application.
- Add a Vercel container target for a branded, synthetic, disposable rehearsal
  environment with secret-to-file projection and platform-port handling.

## 1.0.0 — 2026-11-18

- First public EventMarshal release.
- Rebrand the reusable event operations platform and synthetic demonstration data.
- Add the EventMarshal visual identity, launch site and public CI workflow.
- Retain role-based access, rehearsal isolation, registration, participant tools,
  judging, live display, quiz, notification, API and MCP capabilities.
