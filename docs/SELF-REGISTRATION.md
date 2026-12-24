# Self-registration

People can sign themselves up for the event on a public page, `/register`. Admin sets
it up in **Admin › People & access › Self-registration**.

## What Admin sets

- **Registration is open.** It can be opened only on a hosted event with its address set
  (`EVENTMARSHAL_PUBLIC_URL`) and mail configured, and while Live data is active.
  Rehearsal sends no email.
- **Limit.** The most self-registrations to accept. 0 means no limit beyond the event's
  places.
- **Introduction** shown above the form (optional).
- **Consent text** (optional). People must tick it to register. If Admin changes it,
  links sent earlier stop working and those people fill in the form again.
- **Up to five questions** with short text answers, each optional or required. Name,
  email and organisation are always asked.
- **Download registrations** gives a CSV of self-registered people and their answers.
  It leaves out anyone whose place was since given to someone else.

## What the person does

1. They fill in the form. Nothing is created yet. They always see the same answer,
   "Check your email", whether or not the address is already known.
2. They get an email with a one-time link that works for 3 days. A known address gets
   a sign-in email instead of a second place.
3. They open the link and press **Continue**, as with staff invites. This takes their
   place on the roster, creates their participant access with their email address, and
   signs them in. Later they sign in with their email address (code or link).

## Places

- With Judging off, a registration takes the next free place, and the event grows when
  every place is taken (see EVENT-SETUP.md, People and teams).
- With Judging on, only open places can be taken. When there are none, the form says
  registration is full.

## Protection

- The form has rate limits per address and per network address, and a hidden field
  that only robots fill in.
- The confirmation email contains no text from the form, so the form cannot be used to
  send someone a message.
- When a person loses their place (removed, moved or replaced), their answers are deleted.
- Links are single-use and stored only as digests. They wait for a button press, so
  mail scanners that open links use nothing.

## Going Live

Run **Go Live** (Rehearsal → Live) *before* you open registration. Going Live replaces
Live data with a fresh event. If people have already registered themselves in Live, Go Live
refuses to run and says how many. To continue anyway, download the registrations, tick
**Discard** in the Go Live panel and review again; they are then removed and must register
again. Registration settings are kept but closed. The Admin's choice is recorded in the audit.

## Limits on abuse

Besides the per-address and per-network limits, no more than 100 people can confirm in
an hour, however many addresses are used. Set a **Limit** for public events.

Not included yet: ticket types, a waitlist and an approval queue.
