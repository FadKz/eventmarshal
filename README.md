# EventMarshal

![EventMarshal](brand/logo-horizontal-dark.svg)

**The event-day operating system.** EventMarshal is an open, self-hosted platform
for registration, participant preparation, judged sessions, audience
interaction, results, announcements and room displays.

[Website](https://eventmarshal.hostme.fyi) · [Disposable demo](https://demo-eventmarshal.hostme.fyi) · [Brand assets](brand/README.md) ·
[Agent API and MCP guide](docs/AGENT-GUIDE.md) · [Security](SECURITY.md)

EventMarshal was previously named KevenOS, and briefly RoomMarshal.

## Roles

Guest, Participant, Judge, Registration, Organizer, Scoring Desk and Admin use
one password-style sign-in. Authorization is enforced on the server. Live and
Rehearsal data remain separate.

## Local run

```bash
python3 server.py --host 127.0.0.1
```

Local startup creates synthetic credentials in `config.json`. For hosted use,
set `EVENTMARSHAL_HOSTED=1`, project credentials from read-only secret files and configure
`EVENTMARSHAL_PUBLIC_URL`. Never commit the generated configuration or `data/` directory.

Other devices must use HTTPS. `EVENTMARSHAL_PUBLIC_URL` must be an `https://` address
(plain `http://` only for `localhost`); without one, a local kit answers only on the
computer it runs on. Venue options are in [`docs/HTTPS.md`](docs/HTTPS.md).

Hosted events support passkey sign-in, and `EVENTMARSHAL_ADMIN_PASSKEY_REQUIRED=1` limits
Admin to passkey sessions. See [`docs/PASSKEYS.md`](docs/PASSKEYS.md).
Staff and judges can be invited with one-time links, and anyone with an email address
on their account can sign in with an email code when mail is configured. See
[`docs/INVITES.md`](docs/INVITES.md). Name the first Admin with `EVENTMARSHAL_ADMIN_EMAIL`; recovery
and the retirement of the `EVENTMARSHAL_PASSWORD` sign-in are in
[`docs/ADMIN-SETUP.md`](docs/ADMIN-SETUP.md). Single sign-on with Google, Microsoft Entra ID
or Authentik is optional; see [`docs/SSO.md`](docs/SSO.md).

## Optional integrations

- Mail: any SMTP provider on port 587, 2525 or 465 with verified TLS
  (`EVENTMARSHAL_SMTP_TRANSPORT=smtp`, `EVENTMARSHAL_SMTP_HOST`, `EVENTMARSHAL_SMTP_PORT`,
  `EVENTMARSHAL_SMTP_USERNAME`), or the Unix-socket relay; plus `EVENTMARSHAL_MAIL_SENDER`
  and the SMTP password secret. See [`docs/MAIL.md`](docs/MAIL.md). Emailing
  sign-in details also needs `EVENTMARSHAL_PUBLIC_URL`.
- Push: `EVENTMARSHAL_VAPID_SUBJECT` and a VAPID private key.
- AI: one OpenAI-compatible address, key and model for every AI feature, on this computer,
  through a gateway or at a provider. Set it in Admin › AI or with `EVENTMARSHAL_AI_BASE_URL`,
  `EVENTMARSHAL_AI_MODEL` and `EVENTMARSHAL_AI_API_KEY`; see [`docs/AI-CONNECTION.md`](docs/AI-CONNECTION.md).
- Agent API/MCP: a digest-only principals file plus deployment-specific
  `EVENTMARSHAL_AGENT_REALM`, `EVENTMARSHAL_AGENT_PERSONA` and `EVENTMARSHAL_AGENT_AUDIENCE` values.

The app works without optional integrations and uses deterministic templates
when AI is unavailable.

## Container

```bash
docker build -t eventmarshal:1.2.0 .
docker run --rm -p 8080:8080 -v eventmarshal_data:/data eventmarshal:1.2.0
```

Open `http://localhost:8080` on the same computer. Other devices need a reverse
proxy with HTTPS and `EVENTMARSHAL_PUBLIC_URL`; see [`docs/HTTPS.md`](docs/HTTPS.md). The separate public landing page builds from `Dockerfile.website`.

For a small hosted event, [`compose.event.yaml`](compose.event.yaml) provides
one app, PostgreSQL and a Caddy HTTPS proxy. See
[`docs/SELF-HOSTING.md`](docs/SELF-HOSTING.md) for sizing, secrets, backups and
qualification. The minimal SQLite configuration remains available.

## Database choice

EventMarshal supports SQLite, PostgreSQL and Supabase. SQLite remains the default for
a single container with a persistent volume. PostgreSQL and Supabase share the
same PostgreSQL-compatible implementation and are the supported choice for
multiple application instances or serverless/container scale-out. Live and
Rehearsal use separate schemas in the same database. Configuration, migration,
qualification and recovery guidance is in [`docs/DATABASES.md`](docs/DATABASES.md).

## Disposable Vercel demo

`Dockerfile.vercel` runs the real application as a branded synthetic rehearsal
on Vercel Containers. The production demo uses a shared Supabase database so
cold starts and scale-out preserve sessions and rehearsal changes. Role-named
synthetic credentials keep the public demo easy to enter; do not use them for a
real event. Setup, verification and rollback are documented in
[`docs/VERCEL-DEMO.md`](docs/VERCEL-DEMO.md).

To host a real event on your own Vercel account, run the same image in event
mode with your own domain and database: see
[`docs/VERCEL-EVENT.md`](docs/VERCEL-EVENT.md).

## Verify

```bash
python3 -m pip install -r agent-requirements.txt
PYTHONPATH=.:tests python3 -m unittest discover -s tests -p 'test_*.py'
npm ci
npm run lint
npm test
docker build --platform linux/amd64 -t eventmarshal:1.2.0 .
```

Bundled content and quiz files are synthetic examples. Replace them for each
event and review every public-facing string before deployment.

## Tests and releases

Every pull request and push to `main` runs the Python and browser-unit suites,
dependency audit, sanitization policy, version consistency checks, both Docker
builds, and release packaging. A qualified candidate archive is retained as a
GitHub Actions artifact for 14 days.

To prepare a public release, update the version in `package.json`, `server.py`,
`package-lock.json`, `Dockerfile`, `compose.yaml`, and `CHANGELOG.md`, merge the green change, then
push the matching tag (for example `v1.2.0`). GitHub reruns the complete
qualification suite and prepares a 90-day release candidate containing:

- the complete source archive;
- a standalone website and brand archive;
- release notes extracted from the changelog;
- a machine-readable manifest; and
- SHA-256 checksums.

Final GitHub Releases require deliberate review and publication by FadKZ, so
the public release is attributed to the project owner rather than an automation
account. The workflow has read-only repository permission and never publishes
a release or pushes a container image automatically.

Prepare and inspect the same artifacts locally:

```bash
python tools/release.py validate --tag v1.2.0
python tools/release.py build --tag v1.2.0 --output dist
sha256sum --check dist/SHA256SUMS
```

## License

EventMarshal is released under the [MIT License](LICENSE). The EventMarshal name and
logo identify this project; forks should avoid implying endorsement.

EventMarshal has been developed with assistance from AI coding tools. Design,
implementation, review and release decisions remain the responsibility of the
project's human contributors.
