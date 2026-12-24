# Screen design and event logo

How the event looks belongs to the event, not to its data: Live and Rehearsal share it
and Go Live and the Live reset keep it.

## Screen design

Organizers and Admins open **Event Operations › Screen design**.

- **Templates.** Nine light ones (Daylight, Paper, Ivory, Blossom, Citrus, Coast, Meadow,
  Playground, Seminar) and twelve dark ones (Midnight, the default, then Keynote, Studio,
  Arcade, Gala, Garden, Festival, Summit, Galaxy, Ember, Terminal, Noir). Each sets the
  arrangement, colours, backdrop, title type, corners and graphics. Use a light one in a
  bright room and a dark one in a dim hall.
- **Arrangement.** How a section is put together: side by side, centred, poster (huge type
  and an oversized graphic), colour panel, or tiles. Portrait screens and phones keep one
  column, and quiz standings beside a section use side by side.
- **Graphics.** Illustrations, stickers, line drawings, building-block patterns, line icons
  or none.
- **Style.** Change any of those, the logo size, gentle motion, and whether the clock,
  day progress and Up next are shown.
- **Sections.** Each agenda item gets a graphic that fits its title and a layout that fits
  its content. Choose another graphic or layout for any one of them. Pitches, scores, the
  Final and awards keep their own layouts and take the colours and type.
- **Preview.** The preview is the real room screen, shown for the section you select, with
  samples for quiz results, winners and the holding screen.
- **Draft and publish.** Edits are saved as a draft. The room changes only when you press
  **Publish to screen**. **Restore previous design** undoes the last publish.

The background colour decides whether a design is light or dark. Text keeps at least 4.5:1
contrast on its own background and boxes: in-between backgrounds move to clearly light or
clearly dark, and text colours away from them, until they pass. On a light design a logo
that would not stand out gets a dark plate. Motion also stops when the
display computer asks for reduced motion.

### Design it for me

Describe the look, and the designer proposes colours, type, a backdrop, and a graphic and
layout for each section. The proposal becomes a draft for you to review.

With a model connected, it receives the request, the event name, type and venue, agenda
times and titles, and up to five colours from the logo. It never receives people, scores
or messages. Its answer passes the same checks as any other input. To connect one:

- set `EVENTMARSHAL_DESIGN_AI_ENABLED=1`, and
- configure the AI gateway (`EVENTMARSHAL_AI_BASE_URL` and `EVENTMARSHAL_AI_API_KEY`), or
  `TM_LLM_GATEWAY_URL` (HTTPS) and `TM_LLM_GATEWAY_KEY`.

Without both, no model is called. The page says so, and suggests a look from the words
used, the agenda and the logo colours.

### Agents

`display.design` (scope `event:read`) reads the templates, options, agenda section ids and
current design. `display.design_draft` (scope `event:write`) saves a draft with a note
about what was chosen. Agents cannot publish: a person does that on the Screen design page.

## Event logo

Admins upload it in **Admin › Event basics › Event logo**. It replaces the EventMarshal mark
in the top left of every page, including the pages before sign-in, and the event name on
the room screen and the holding screen. Without a logo, the room screen shows the event
name. Emails do not carry the logo.

PNG, SVG, JPEG and WebP files work. The browser trims empty edges and turns the file into
a PNG or WebP of up to 220 KB; the server accepts nothing else, so an SVG is never stored
or served. Use the white background for a dark logo. The logo is public, and
so is the event name once there is a logo, because it describes the image.

## Endpoints

| Endpoint | Who | What |
|---|---|---|
| `GET /event-logo` | Everyone | The image |
| `GET`, `POST /api/admin/event-logo` | Admin | Read, replace or remove the logo |
| `GET`, `POST /api/desk/design` | Organizer, Admin | Read the design; `save`, `publish`, `discard` or `restore` |
| `POST /api/desk/design-ai` | Organizer, Admin | Ask the designer for a proposal; saves nothing |

Send the `revision` you read. A stale one returns `409` with `design_changed` or `logo_changed`.

## Adding a graphic, template or colour

`event_design.py` lists what is allowed, and `static/live-theme.js` draws it. The hall
player and the plain display use its CSS variables: `--bg1`, `--bg2`, `--glass`, `--glass2`,
`--line`, `--ink`, `--mut`, `--c1`, `--c2`, `--c3`, `--gold` (all safe as text), `--on1` to
`--on3` (text on `--c1` to `--c3`), `--t1`, `--t2` (the same accents as chosen, for shapes only), `--font-head`,
`--head-weight`, `--head-track`, `--head-scale` and `--round`. New scenes should use these
and not fixed colours. `tests/test_live_theme.js` checks contrast for every template.
Typefaces are bundled under the SIL Open Font License (`static/fonts/OFL.txt`).
