# Vercel demo deployment

The Vercel project is a public demonstration of the sanitized EventMarshal package.
It runs the real application and branded UI from
`Dockerfile.vercel`, always starts in Rehearsal, and contains only bundled
synthetic content.

## Shared demo database

Vercel Containers are stateless and can scale to multiple instances. The
production demo therefore selects the Supabase backend and keeps event context,
sessions, synthetic rehearsal data and editable content in one shared database.
The app serializes first-start schema migration and seeding, and CI starts two
independent processes to prove that context, sessions and edits cross instances.
The container binds its protected startup listener before database migration;
`/healthz` waits for full readiness and returns a retryable 503 only if the
one-time bootstrap exceeds two minutes. Current schemas use a constant-time
validation path on later cold starts.

This remains a public synthetic demonstration. Do not enter attendee data or
use the role-named credentials for a real event. A persistent SQLite volume or a
dedicated PostgreSQL/Supabase project is supported for real deployments.

## Git deployment

- Git source: `https://github.com/FadKz/eventmarshal`
- Production URL: the project's custom domain, also set as `EVENTMARSHAL_PUBLIC_URL`
  for Production. `https://eventmarshal-demo.vercel.app` keeps working.
- Production branch: `main`
- Container target: `Dockerfile.vercel`
- Compute region: `dub1`, alongside the current demo database in `eu-west-1`.
  Change this setting if the database moves. Public static responses allow a
  short shared-cache lifetime; confirm cache hits on the deployed platform.
- Health route: `/healthz`
- Optional integrations: disabled

The Vercel project must define these encrypted environment variables for
Production and Preview. Values are held in the governed secret store and are
never committed:

- `EVENTMARSHAL_PASSWORD`
- `EVENTMARSHAL_GUEST_PASSWORD`
- `EVENTMARSHAL_VIEW_KEY`
- `EVENTMARSHAL_SESSION_SECRET`
- `EVENTMARSHAL_DB_BACKEND=supabase`
- `POSTGRES_URL` (injected by the Supabase Marketplace integration)
- `EVENTMARSHAL_DB_SCHEMA_PREFIX` (Production schema prefix)
- `EVENTMARSHAL_PUBLIC_URL` (Production only): the `https://` custom domain

`EVENTMARSHAL_VERCEL_MODE` stays unset (or `demo`) on this project.

`tools/vercel_entrypoint.py` validates all four values before writing anything,
projects them into mode-0600 files under `/tmp`, removes the values from the
application environment, adopts Vercel's assigned `$PORT`, and starts the app
in hosted Rehearsal mode.

## Address and passkeys

Passkeys and sign-in links are tied to one hostname. Production uses
`EVENTMARSHAL_PUBLIC_URL` when it is set, otherwise Vercel's stable production
domain (`VERCEL_PROJECT_PRODUCTION_URL`). It never uses the per-deployment
`VERCEL_URL`, which changes on every deploy. A changed `EVENTMARSHAL_PUBLIC_URL`
takes effect at the next deployment.

Preview deployments require Vercel's full Git commit SHA and use a schema
prefix derived from it, overriding the configured prefix. This keeps Preview
state separate from Production and from other commits. Each commit creates its
own pair of schemas; an administrator must review and remove obsolete preview
schemas separately. A Preview without a commit SHA fails before startup.

The synthetic demo passwords are deliberately simple and equal to the selected
role: `admin`, `organizer`, `scoring`, `registration`, `judge`, `participant`
and `guest`. This behavior requires `EVENTMARSHAL_DEMO_ROLE_PASSWORDS=1`, which the
Vercel entrypoint sets; normal deployments retain the stronger password rules.

The demo also shows the Engagement Hub (`EVENTMARSHAL_ENGAGEMENT_V2=1` is the
demo default). Set `EVENTMARSHAL_ENGAGEMENT_V2=0` in the Vercel project to hide
it. Event mode and other deployments keep it off unless you set it.

### Sign-in on the demo

The demo keeps the role-named passwords and the owner password, and leaves the
newer sign-in methods inactive:

- Mail is always off, so there are no emailed invites or email codes.
- Do not set `EVENTMARSHAL_ADMIN_EMAIL` or `EVENTMARSHAL_ADMIN_RECOVERY` on the demo. The
  Admin passkey requirement stays off without them.
- Do not configure single sign-on (`EVENTMARSHAL_OIDC_*`).

The demo image refuses to start when any of these, or `EVENTMARSHAL_SMTP_ENABLED=1`,
is set, and points to event mode instead.

Passkeys work on the demo's custom domain. A passkey saved there does not work
on `eventmarshal-demo.vercel.app` or on a Preview URL, and the reverse is also true.
Each Preview uses its own deployment address. Preview data is disposable anyway.

To run a real event on Vercel, use event mode as described in
[VERCEL-EVENT.md](VERCEL-EVENT.md), or self-host as described in
[SELF-HOSTING.md](SELF-HOSTING.md).

## Preview builds and registry capacity

Every Preview build pushes a new image to the project's Vercel Container
Registry, which refuses pushes once it holds its maximum number of images.
When that happens, every Preview fails a few seconds in with
`denied: repository has reached the maximum allowed number of images`, even
though the image itself builds.

To slow this down, `vercel.json` sets `ignoreCommand` to
`tools/vercel-ignore-build.sh`. It skips a Preview only when no file that goes
into the Vercel image (the `COPY` sources of `Dockerfile.vercel`, plus
`Dockerfile.vercel`, `vercel.json`, `.dockerignore` and the script itself)
changed since the branch's last successful deployment
(`VERCEL_GIT_PREVIOUS_SHA`). Changes limited to tests, CI, the website, the
changelog or root documentation are skipped. Production always builds, and so
does any Preview the script cannot compare, such as a branch's first push.
The branch's previous Preview stays live when a build is skipped.

The registry has no automatic retention. When it fills anyway, delete old
preview-only images from the registry, keeping the current production image,
its rollback images and the latest Preview of each open branch, then redeploy
the failed Previews. Deleting an image makes that old Preview unavailable.

## Verify

1. Confirm the Vercel deployment was built from the expected `main` commit.
2. Request `/healthz` and require HTTP 200 with `{"ok": true}`.
3. Confirm the sign-in page carries EventMarshal branding.
4. Sign in as Guest and confirm the event overview uses synthetic content.
5. Sign in as Admin, confirm the Rehearsal pill, and exercise profile switching.
6. Confirm a new branch creates a Preview deployment through the GitHub
   integration.

## Rollback

Use Vercel's deployment history to promote the preceding healthy deployment.
The shared database is retained during an application rollback. Use the
Supabase backup/recovery controls for database recovery; never point an older
application at a newer schema without verifying compatibility. If the Git
source is faulty, revert the offending merge on GitHub and let `main` produce a
replacement production deployment.

## Preview image capacity

Each distinct container preview can create a registry image. If Vercel's
build log says the repository has reached its image limit, inspect the
project's registry images and deployment history before removing anything.
Identify the active production image and all rollback images; retain those,
the latest usable preview and any artifacts still needed for review. An
untagged image is not necessarily unused. Remove only explicitly identified,
superseded preview artifacts whose source can be rebuilt, then rebuild the
failed **preview** and verify it. Removing an image can make an older preview
unavailable. Do not delete a repository, prune blindly, or redeploy production
to test registry cleanup.
