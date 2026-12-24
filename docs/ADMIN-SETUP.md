# First Admin and Admin recovery

Hosted mode (`EVENTMARSHAL_HOSTED=1`) with an `https://` `EVENTMARSHAL_PUBLIC_URL`. Nothing
secret goes into environment variables for this; EventMarshal creates the secrets itself.

## First Admin

1. Set `EVENTMARSHAL_ADMIN_EMAIL` (and optionally `EVENTMARSHAL_ADMIN_NAME`) and start the server.
2. Until setup is complete, each start makes sure that person has an Admin account and
   prints a setup link to the server log. An existing account with that address that does
   not hold Admin is never promoted by this; the log says so.
   The log line looks like:
   `EventMarshal admin setup: first Admin setup for … Open within 30 minutes: https://…/welcome#setup=…`
   With mail configured (`docs/MAIL.md`) the link is also emailed to that address with a
   6-digit code, and the page asks for the code, so a leaked log line alone is not enough.
   The code is never logged. If the email cannot be sent, the link is withdrawn and the
   log says so: fix mail and restart (for recovery, set a new `EVENTMARSHAL_ADMIN_RECOVERY`
   value).
3. Open the link, press Continue and save a passkey. Admin opens after that.
4. Follow **Start here** on Admin › Today: event basics, the optional AI connection
   ([AI-CONNECTION.md](AI-CONNECTION.md)), then people and access.

The link lasts 30 minutes and is used up when the passkey is saved; any other session
started from it ends then. A start while a link is still valid does not issue another
one; after it expires, restart for a new one.

Naming the first Admin also turns the Admin passkey requirement on
(`EVENTMARSHAL_ADMIN_PASSKEY_REQUIRED` defaults to on when `EVENTMARSHAL_ADMIN_EMAIL` is set; set it
to `0` to opt out). Setup is complete when any Admin account saves a passkey while
`EVENTMARSHAL_ADMIN_EMAIL` is set (through the setup link or otherwise), or when a start with
`EVENTMARSHAL_ADMIN_EMAIL` set finds an Admin who already has one. Then
`EVENTMARSHAL_ADMIN_EMAIL` is ignored (the log says it can be removed). On Vercel the variable
stays set until you delete it in the project settings; that is harmless.

## The owner password is retired

`EVENTMARSHAL_PASSWORD` keeps working as the owner sign-in until setup is complete. From then
on, in hosted mode, it no longer signs in and existing owner sessions end. Use recovery
(below) instead. Installs that never set `EVENTMARSHAL_ADMIN_EMAIL`, the public demo
(`EVENTMARSHAL_DEMO_ROLE_PASSWORDS=1`) and local event kits keep the owner password.

## Recovering Admin access

In order of preference:

1. Use another passkey: a synced one (iCloud Keychain, Google Password Manager,
   1Password) or a second device. Add a second passkey on Home.
2. Ask another Admin to **Remove all passkeys** for you, then sign in with your password,
   an invite or an email code and add a new passkey.
3. **Re-arm through a redeploy.** Set `EVENTMARSHAL_ADMIN_RECOVERY` to a new random value of
   at least 16 characters, keep `EVENTMARSHAL_ADMIN_EMAIL` set to the Admin to recover, and
   redeploy (Vercel) or restart (self-hosted).

On start, when the recovery value differs from the last one used (kept only as a keyed
digest in the database), EventMarshal issues a fresh setup link for that address, delivered
like the first-Admin link. If the account was removed it is recreated, and if it lost the
Admin role the role is restored. Other Admins with an email address are told.

Recovery only adds. It never resets the database, removes accounts or passkeys, rotates
`EVENTMARSHAL_SESSION_SECRET` or touches event data, and survives the live transition. Old
passkeys stay until the recovered Admin removes them. The same value never works twice,
so leaving it set is harmless. It needs deployment access, which is already owner-level
trust.
