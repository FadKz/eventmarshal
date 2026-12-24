# Event setup: the event record and modules

Every install describes one event. The event record holds what the event is and
which parts of EventMarshal it uses. Live and Rehearsal share it, so a rehearsal
always practises the same event.

| Field | Notes |
|---|---|
| Name | Shown on every screen, the guest guide and emails. Up to 120 characters. |
| Start and end date | Optional, `YYYY-MM-DD`. The end date can be left empty for one-day events. |
| Venue | Optional, up to 160 characters. |
| Time zone | An IANA name such as `Europe/London`. Stored for schedules and exports. |
| Template | `pitch_competition` or `general`. Picking one sets the default modules. |
| Modules | Judging, Quiz and Audience engagement, each on or off. |

An install that has never saved a record reads as a Pitch competition with every
module on, using the name and venue from the event content.

## Templates

- **Pitch competition**: teams pitch to judges in timed rounds, with scores, a
  Final and awards. Judging, Quiz and Audience engagement are on.
- **General event**: workshops, meetups, single-track conferences and internal
  events. Judging and Quiz are off and Audience engagement is on. Saving it with
  `starter_agenda: true` replaces the agenda with a six-item starter agenda. The
  previous agenda stays in content history and can be restored.

## What a module switch does

A module that is off:

- refuses its API routes with `404 {"code": "module_off"}` and its agent commands
  with `409 module_off`;
- is not offered as a dashboard. Existing grants (judges, Judging Operations) are
  kept and come back when the module is turned on again;
- drops out of the room screen. With Judging off there are no scores, stations,
  podium or Final, and the prep, pitch, scores, final and awards scenes show as the
  information scene. Agenda edits cannot add those scenes.

Turning a module off never deletes its data. Some switches are locked while they
are in use:

- Judging stays on while Live has score sheets, the Final has started, or a pitch
  clock is running. Rehearsal data does not count.
- Quiz stays on while a quiz question is open, in the quiz or the Engagement Hub.
- Audience engagement stays on while audience questions are live, or while an
  Engagement Hub poll question or survey is open.

The Engagement Hub serves both modules. Its routes, its `engagement.*` agent
commands and the Engagement Operator dashboard stay available while Quiz or
Audience engagement is on, and answer `module_off` with module `hub` only when
both are off. Inside the hub, quizzes need Quiz, and polls, surveys, session
ratings and audience questions need Audience engagement. Staff can still close,
reveal and finish a run, stop sharing it and archive drafts after its module is
turned off.

With Judging off, Event size accepts zero judges. Set at least one judge before
turning Judging back on.

## People and teams

Every participant is a person on the roster. Teams are an optional group:

- The event **uses teams** while Judging is on, or when Event settings put more than one
  person in each team. Then the roster, the Registration Desk and the help queue show team
  numbers, and with Judging also stations and rounds.
- Otherwise each person has a place of their own. Admin › People & access › Roster is a
  plain list of names with an optional organisation, and the desk, help queue and role
  assignments show the person's name without a team.

Each person keeps a stable place number behind the scenes, so their sign-in, help
requests, check-in and workspace stay attached to them when the list changes.

**Walk-ins.** With Judging off, Registration never runs out of room. A walk-in takes the
next free place, and when every place is taken the event grows by one place. Admin can
also add places with **Add 10 places**, or by importing a longer spreadsheet
(`name, organisation`). With Judging on, the number of places decides stations and
rounds, so it is changed only by Admin in Event settings.

Agents use `people.list` to read everyone as a person and `people.walk_in` to register
an arrival without choosing a place.

## Admin and agents

- `GET /api/admin/event` returns the record, the templates, each module with the
  reason it is locked, and agenda items that would conflict with Judging off.
- `POST /api/admin/event` saves it. Send the `revision` you read; a stale revision
  returns `409 event_changed`.
- Agents read `event.record` and change it with `event.update` (scope
  `event:write`, prepare then execute like other commands).
