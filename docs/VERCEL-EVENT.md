# Running a real event on Vercel

This guide is for anyone, person or AI agent, who wants to host their own
EventMarshal event on their own Vercel account. It uses the same container image as
the public demo (`Dockerfile.vercel`) in **event mode**. To run on your own
server instead, follow [SELF-HOSTING.md](SELF-HOSTING.md).

Event mode differs from the demo in four ways:

- It needs your own `https://` domain. Passkeys, single sign-on and every
  emailed link are tied to that one hostname, so the changing `*.vercel.app`
  deployment addresses are never used.
- It needs a PostgreSQL or Supabase database. Vercel containers lose local
  files whenever they stop, so SQLite is refused.
- It keeps the event in Live once you switch to it. Cold starts and new
  instances don't move it back to Rehearsal.
- It has no role-named passwords. Any left in the database by an earlier demo
  start are turned off. Mail and single sign-on work when you set them up.

The demo refuses to start with real-event settings (`EVENTMARSHAL_ADMIN_EMAIL`,
`EVENTMARSHAL_ADMIN_RECOVERY`, mail or single sign-on), so a project that forgot
`EVENTMARSHAL_VERCEL_MODE=event` fails at start instead of running as a demo.

Push notifications and the Event Assistant stay off on Vercel, because they need
sidecars or long-running background work. Other AI features work with a gateway or
provider: set it in Admin › AI, or set `EVENTMARSHAL_AI_BASE_URL`, `EVENTMARSHAL_AI_MODEL` and
`EVENTMARSHAL_AI_API_KEY`. See [AI-CONNECTION.md](AI-CONNECTION.md).

## What you need

- A Vercel account that can deploy containers.
- A domain or subdomain you control, such as `event.example.org`.
- A PostgreSQL database. The simplest choice is the Supabase integration from
  the Vercel Marketplace. Any PostgreSQL server reachable over TLS works too.
- Optional: an SMTP provider for invites and sign-in emails ([MAIL.md](MAIL.md)).
- Optional: Google, Microsoft Entra or Authentik for single sign-on ([SSO.md](SSO.md)).

## Steps

1. **Create the project.** Fork or import this repository into a new Vercel
   project. Don't reuse the demo's project or database. Set the container
   target to `Dockerfile.vercel` and choose a compute region close to your
   database.
2. **Connect the domain.** In the project, open Settings → Domains, add your
   domain and create the DNS record Vercel shows you. On Cloudflare, set the
   record to **DNS only** (grey cloud) so Vercel can issue the certificate.
   Wait until Vercel shows the domain as valid. Then edit the project's
   `*.vercel.app` production domain and redirect it to your domain, so people
   only ever use the address their passkeys belong to.
3. **Connect the database.** Add the Supabase integration to the project, which
   injects `POSTGRES_URL`, or set `EVENTMARSHAL_DATABASE_URL` to your own
   `postgresql://` URL.
4. **Set the environment variables** below. Mark the secret ones as sensitive.
   Set `EVENTMARSHAL_VERCEL_MODE` for **all** environments: with it, Preview builds
   are skipped, and the image refuses to start as a Preview, so no Preview ever
   touches the event's data or secrets. Set everything else for Production.
5. **Keep Deployment Protection on.** In Settings → Deployment Protection, keep
   Vercel Authentication on (Standard Protection). Every deployment also has
   its own `*.vercel.app` address that reaches the same database, and this
   keeps those addresses private to your Vercel team.
6. **Deploy** from the production branch.
7. **Create the first Admin.** Open `https://<your domain>/healthz` once so a
   container starts, then open the project's runtime logs in Vercel and find
   the line starting with `EventMarshal admin setup:`. With mail set up, the
   link is also emailed to `EVENTMARSHAL_ADMIN_EMAIL`. Open the link on your domain
   and save a passkey. From then on, `EVENTMARSHAL_PASSWORD` stops working and the
   Admin signs in with the passkey. Details are in [ADMIN-SETUP.md](ADMIN-SETUP.md).
8. **Invite your team** from the Admin dashboard ([INVITES.md](INVITES.md)).
   A new event starts in Live. Switch to Rehearsal to practise, then back to
   Live on event day.

## Environment variables

| Variable | Required | Value |
| --- | --- | --- |
| `EVENTMARSHAL_VERCEL_MODE` | Yes, all environments | `event` |
| `EVENTMARSHAL_PUBLIC_URL` | Yes | `https://` plus your domain, such as `https://event.example.org`. No path. |
| `EVENTMARSHAL_ADMIN_EMAIL` | Yes | The first Admin's email address |
| `EVENTMARSHAL_DB_BACKEND` | Yes | `supabase` with the Supabase integration, otherwise `postgres` |
| `EVENTMARSHAL_DATABASE_URL` | Unless `POSTGRES_URL` is injected | `postgresql://…` |
| `EVENTMARSHAL_DB_SCHEMA_PREFIX` | No | Schema name prefix, default `eventmarshal` |
| `EVENTMARSHAL_PASSWORD` | Yes, sensitive | Long random value. Owner sign-in until the first Admin saves a passkey. |
| `EVENTMARSHAL_GUEST_PASSWORD` | Yes, sensitive | Long random value |
| `EVENTMARSHAL_VIEW_KEY` | Yes, sensitive | Long random value |
| `EVENTMARSHAL_SESSION_SECRET` | Yes, sensitive | Long random value. Changing it signs everyone out. |
| `EVENTMARSHAL_ADMIN_NAME` | No | The first Admin's display name |
| `EVENTMARSHAL_ADMIN_RECOVERY` | Only to recover | See "Recovering Admin access" below |

A long random value can come from `openssl rand -base64 32`.

**Mail (optional).** Vercel can't run the mail relay sidecar, so use a direct
connection: `EVENTMARSHAL_SMTP_ENABLED=1`, `EVENTMARSHAL_SMTP_TRANSPORT=smtp`,
`EVENTMARSHAL_SMTP_HOST`, `EVENTMARSHAL_SMTP_PORT` (587, 2525 or 465),
`EVENTMARSHAL_SMTP_USERNAME`, `EVENTMARSHAL_MAIL_SENDER`, `EVENTMARSHAL_MAIL_HELO`,
`EVENTMARSHAL_MAIL_ID_DOMAIN` and the sensitive `EVENTMARSHAL_SMTP_PASSWORD`. The
container starts only if the transport is `smtp`.

**Single sign-on (optional).** Set the `EVENTMARSHAL_OIDC_*` client IDs from
[SSO.md](SSO.md), and the client secrets `EVENTMARSHAL_OIDC_GOOGLE_CLIENT_SECRET`,
`EVENTMARSHAL_OIDC_ENTRA_CLIENT_SECRET` or `EVENTMARSHAL_OIDC_AUTHENTIK_CLIENT_SECRET` as
sensitive variables. Register this redirect URI with the provider:
`https://<your domain>/api/access/oidc/callback`.

The image writes each secret to a private file at start and removes it from
the application's environment, as the demo does. It also removes keys that
integrations inject but EventMarshal never uses, such as the Supabase service-role
key. The database URL stays, because the application connects with it.

## Recovering Admin access

Set `EVENTMARSHAL_ADMIN_RECOVERY` to a new random value of at least 16 characters,
keep `EVENTMARSHAL_ADMIN_EMAIL` set to the Admin to recover, and redeploy. Vercel
applies changed variables only to a new deployment. A fresh setup link then
appears in the runtime logs, and is also emailed if mail is set up. Event data
is not touched. See [ADMIN-SETUP.md](ADMIN-SETUP.md).

## Changing the domain

Passkeys belong to the hostname they were saved on. If you move the event to
another domain, update `EVENTMARSHAL_PUBLIC_URL` and redeploy. Everyone then signs
in another way (invite, email code, single sign-on or password) and adds a new
passkey. Admins recover through `EVENTMARSHAL_ADMIN_RECOVERY`.

## Verify

1. `https://<your domain>/healthz` returns HTTP 200 with `{"ok": true}`.
2. The runtime log shows `Address   https://<your domain>` and no
   `EventMarshal cannot start` line.
3. The role-named demo passwords (`admin`, `organizer`, …) are refused.
4. After switching to Live, redeploying keeps the event in Live.

## Backups and rollback

Event data lives only in the database. Use your database provider's backups,
for example Supabase point-in-time recovery, and take one before event day.
Roll back the application with Vercel's deployment history, but never run an
older image against a database that a newer release has migrated. The
application refuses to start on a newer database schema; restore the matching
database backup first.
