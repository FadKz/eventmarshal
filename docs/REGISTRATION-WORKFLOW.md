# Registration Desk

The desk opens on **Check in**, one screen for the whole arrival. **Help & notes** holds
the help inbox, venue readiness and handover notes; its badge counts open help requests.

## Checking people in

Type part of a name, an organisation or a team number. Words can be combined, accents are
ignored, and a number matches that team exactly. If nothing matches as typed, the desk
suggests similar spellings.

- **Enter** checks in the only match and clears the search for the next person. With several
  matches, or only a similar spelling, Enter does nothing until someone is chosen with the
  arrow keys. **/** jumps to the search and **Esc** clears it.
- When the results are one team, **Check in all** records everyone still missing from it.
- The receipt names the person and, when the event uses them, their team, station and round.
  It says who the team is still waiting for and offers their check-in, the sign-in QR and Undo.
- People sharing a name are marked, so staff check the team or organisation first.

The filters show everyone, people still to come, people here, people here who have not signed
in, and teams with space. **Worth a look** lists teams that are only partly here, earliest
round first. Checking in does not create or reveal a password.

## Scanning check-in codes

People who can already sign in, for example after registering themselves, see **Your check-in
code** on their Today page until the desk has checked them in. Press **Scan** and hold each
phone in front of the camera: the desk shows the name and where to send them, checks them in,
and is ready for the next one. Look at the name before moving on; **Undo** is beside it.

- The camera needs the `https://` event address (or `localhost`) and the browser's permission.
  It turns off when the scanner is closed or the page is hidden. Pictures are read on the
  device and never sent.
- A USB or Bluetooth scanner that types like a keyboard works in the search box, and so do the
  eight characters under the code.
- The code only says who is standing there. It cannot sign anyone in, and it changes with a
  name correction, a move, or between Rehearsal and Live. If it is not recognised, search by name.

## Several desks and weak connections

A check-in, a sign-in QR and a new person are checked against that person or place only, so
desks working at the same time do not block each other. If the place has changed hands, the
desk is told and nothing is saved. Name corrections, moves, swaps and password changes still
require an up-to-date list; after a refusal the list is refreshed and the same dialog can be
reviewed and sent again. Repeating a check-in keeps the first arrival time.

If the connection drops, check-ins stay on the page, marked as not saved, and are sent when it
returns. They are not counted until then, and the browser warns before the page is closed.
They are held in memory only: closing the page or signing out loses them, and signing out
lists the names. Other changes need a connection. The list refreshes every 10 seconds.

## Walk-ins

**Add walk-in**, or the button under a search with no match, starts from the typed name and
shows similar people already on the list. Adding the same name again needs a tick that this is
a different person. When the event uses teams, those with people and space are listed first,
and typing an organisation picks its team.

## Sign-in QR

Show the QR privately after confirming who the person is. It works once, for five minutes. The
card says when their phone has signed in. A new participant's typed password is under
**Can't scan?** and is shown once. **Show the sign-in QR after each check-in** opens the card
automatically on that device for people who have not signed in.

The QR opens the `https://` address in `EVENTMARSHAL_PUBLIC_URL`. Without one, the desk
declines to create the code and asks for it, so a code never points at a placeholder, a
plain-HTTP address or an address the operator did not choose. See [HTTPS.md](HTTPS.md) for
venue setups.

## Details and report

Select a person for their teammates, scenario and assignment. Corrections, moves, swaps and
password actions sit under **Manage team & access**. Undoing a check-in there asks for
confirmation. Judging locks and server permissions apply throughout. **Export PDF** prints the
check-in list and team assignments, with times in the event's time zone.
