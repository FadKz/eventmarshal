# Email

Email is optional. Without it, EventMarshal works normally and Admins share access by
hand. With it, Admins can email sign-in details and messages from the
Notifications page; later releases also use it for invites and sign-in links.

Mail is off unless `EVENTMARSHAL_SMTP_ENABLED=1`, the SMTP password secret file
exists and the transport settings below are complete. Anything missing or unsafe
leaves mail off; nothing falls back to plain text.

## Settings

| Setting | Meaning |
| --- | --- |
| `EVENTMARSHAL_SMTP_ENABLED` | `1` turns mail on. |
| `EVENTMARSHAL_SMTP_TRANSPORT` | `smtp` for a direct provider connection, or `relay` (the default) for the Unix-socket relay. |
| `EVENTMARSHAL_SMTP_HOST` | The provider's SMTP hostname, such as `smtp.provider.example`. No scheme or port. |
| `EVENTMARSHAL_SMTP_PORT` | `587` or `2525` (STARTTLS, required) or `465` (TLS from the start). Default `587`. Port 25 is not accepted. |
| `EVENTMARSHAL_SMTP_USERNAME` | The SMTP login. Defaults to the sender address. Some providers use a fixed name such as `apikey`. |
| `EVENTMARSHAL_SMTP_PASSWORD` | A secret **file** in `EVENTMARSHAL_SECRETS_DIR` holding the SMTP password or API key. |
| `EVENTMARSHAL_MAIL_SENDER` | The From address. The provider must allow it. |
| `EVENTMARSHAL_MAIL_HELO` | The name EventMarshal announces to the server, usually the event hostname. |
| `EVENTMARSHAL_MAIL_ID_DOMAIN` | The domain used in Message-ID headers, usually the sender's domain. |

EventMarshal always verifies the server certificate and hostname, always upgrades to
TLS before sending the password, and always logs in. A server that does not offer
STARTTLS on 587 or 2525 is refused.

Use **Check connection** on the Admin Notifications page to confirm the settings
before relying on them, then send yourself a message from the same page.

## Relay transport

`relay` keeps the original setup: a sidecar exposes `/run/notifications/smtp.sock`
and EventMarshal speaks SMTP with STARTTLS through it to the provider named in
`EVENTMARSHAL_SMTP_HOST`, on port 587. Use it when the app container has no outbound
network access.

## Delivery

- Set up SPF, DKIM and DMARC for the sender's domain with your provider, or
  messages land in spam.
- Each send finishes inside the Admin's request; there is no background queue
  and no automatic retry. Delivery history shows sent, failed and uncertain
  messages.
- Sending is limited to 100 messages a day and 10 a minute, and is disabled in
  Rehearsal.

## Vercel

Vercel blocks outbound port 25 only, so 587, 2525 and 465 work from a Vercel
container, with `EVENTMARSHAL_SMTP_TRANSPORT=smtp` (the relay sidecar is not
available there). The public demo always keeps mail off; a real event in
[Vercel event mode](VERCEL-EVENT.md) can turn it on.
