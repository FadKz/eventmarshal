# Engagement Hub rehearsal guide

This guide describes the experimental version behind `EVENTMARSHAL_ENGAGEMENT_V2`.
Keep the flag off for production until the release checks in
[the implementation plan](ENGAGEMENT-IMPLEMENTATION-PLAN.md) pass.

## Organizer

Quizzes follow the **Quiz** switch in **Admin → Event basics**; polls, surveys,
session ratings and audience questions follow **Audience engagement**. Close an
open question or survey before turning its switch off. Existing results remain.
The Admin settings card only reports the two switches. They are separate from
the deployment feature flag.

1. Open **Event Operations → Engagement Hub**. Choose **New activity**, enter a
   title, choose a scored quiz or an unscored poll, and select its audiences.
2. Add questions, options and, for a quiz, the correct option numbers. A
   multiple-choice question can have several correct options. Set 1–100
   points for each quiz question; the default is one. Polls have no points.
   An optional explanation is visible to attendees only after reveal. Use **Move
   earlier** and **Move later** to arrange the series, then save the draft.
   **Preview question** displays the current unsaved text and a simulated
   reveal; it does not publish, send or score anything.
3. Review the draft and publish a version. Edits after publication do not
   change that version or an already started run.
4. Start a run. Choose a duration from 1 to 3,600 seconds; the default is 15.
   Leave it blank for a question that stays open until it is closed. Open one
   question at a time. Answers stay hidden until the Organizer reveals them,
   unless **Reveal answers automatically when the timer ends** was explicitly
   selected before sending. Timed answers close on the server deadline even
   when no Organizer browser is open. The Organizer can pause and resume an
   open question or add 15 seconds; participants cannot answer while paused.
5. **Share on hall** is a separate confirmed action. The hall sees the prompt
   and timer while the question is open. It receives answer details only after
   reveal. Stopping the share restores the previous hall scene.
6. A closed, unrevealed question can be resent. People who answered retain
   their original answer; other eligible attendees can respond. The Organizer
   sees a response count. Option counts appear only at five or more respondents.
   **Export run analytics** downloads aggregate CSV with its respondent
   denominator and explicitly marks views as untracked. It excludes individual
   answers and prefixes spreadsheet formula-like text.
7. When the activity is over, close its active question and choose **Finish
   run**. This stops hall sharing and keeps results and exports under
   **Completed runs**, where the per-question aggregate results are also
   available. Finish only after revealing any results you intend to
   show; a finished run cannot be resumed.

When the new runner is enabled, new sends through the old Quiz and Audience
controls are blocked. Existing history remains available, and an existing
legacy prompt must close before a new Engagement Hub question opens. All
instances must run the same version and flag; mixed-version rollout is not
qualified.

**Previous quiz and audience history → Check legacy history** shows a read-only
inventory. An old Audience draft can be copied into a new, unpublished poll
after confirmation; its original and historical results are left untouched.
The inventory also counts saved answers and special cases such as voids,
exclusions and predictions. These case counts can overlap. Malformed active
legacy delivery records prevent a new question from being sent. Reset archives
are counted separately with their runs and answer entries; malformed archives
stop the inventory instead of being silently counted as valid.
The app checks that the source still matches the preview and prevents the same
draft from being copied twice. Previous scored runs and responses are not yet
migrated into the new scoring model.

## Participant and guest

A question sent to an eligible audience opens on the attendee's device. If the
person is editing notes or another dialog is open, an **Open event question**
button appears instead. Select an answer and submit it; the page shows a saved
receipt. Retrying the same response after a lost connection does not submit a
second answer. Quiz points appear only for questions the Organizer has revealed;
polls do not show a zero-point score.

Guests join only activities explicitly enabled for guests. Their responses are
associated with their current browser session, not a verified identity. Guest
rejoin and long-term retention policies still require qualification.

## Engagement Operator

When Engagement Hub is enabled, an Admin may give a named staff account the
**Engagement Operator** dashboard. Staff grants are shared between Live and
Rehearsal; the Admin must confirm shared-role changes from Rehearsal. Revoking
the grant signs the account out. Each person should use their own account.

The operator opens **Engagement Operator**, starts an Organizer-published
activity version, chooses a duration or leaves it untimed, and sends questions
one at a time. The console shows the active question, response count and an
indicative countdown. The server controls the deadline. The operator can pause,
resume, add time, close, resend and reveal a question, and separately choose
whether to share it with the hall. Finishing ends the run permanently; reveal
any intended results first. Automatic reveal is not offered in this console.

Operators do not see unpublished drafts, private audience questions,
individual answers or analytics exports, and cannot edit or publish content,
change event settings or manage the agenda. Their view includes only published
activity versions and operational counts. An Admin can open a named operator's
read-only preview or use Support mode; support actions are recorded against
both the Admin and the operator. Organizer and agent permissions do not change
when this role is assigned. All servers must understand the new
role before any operator grant is issued; mixed-version deployments have not
been qualified. Before rolling back to a version that does not recognize the
operator role, revoke every operator grant and verify affected sessions are
closed; disabling the feature flag by itself does not remove those grants.

## Quiz leaderboard

The **Quiz leaderboard** card ranks participants who answered a quiz question
by points from revealed questions, as the previous quiz does. Equal points
share a rank and are listed by name. Guests are never ranked. Staff see full
names (with the team when the event uses teams).

**Show standings on the hall** puts the top five on the hall display with first
name and last initial only. **Announce champion** does the same with an
optional prize line, once no quiz question is open or waiting to be revealed.
Sharing a question on the hall replaces the board; **Hide from the hall**
removes it. Agents use `share_leaderboard` with `show` set to `standings`,
`champion` or `off`, and read `engagement.state` with `collection` set to
`leaderboard`.

## Warm-up and post-test

A published quiz can also run as a self-paced set, as the previous quiz's
warm-up and post-test did. **Start as warm-up** opens every question at once
(close it after a number of minutes, five by default); the warm-up never
scores. After it is finished, **Start as post-test** opens the same quiz again;
when the post-test is finished its points count on the quiz leaderboard.
Attendees answer each set once on their phone. The Quiz leaderboard card shows,
per quiz, the share of correct answers in the warm-up and in the post-test for
the people who took both, once at least five did. Agents use `open_run` with
`test` set to `warmup` or `post`.

## Predictions

With **Judging** and **Quiz** on, the **Predictions** card opens the previous
quiz's two predictions as scored quiz questions for participants:

- **Predict the Final winner**, after the finalists are announced and before
  they pitch. Finalist teams cannot see or answer it.
- **Predict the top scenario**: which scenario's teams score highest on
  average in the preliminary rounds.

Close a prediction before the result is known. Once the Final is published (or
preliminary results are released, for the scenario), **Resolve from results**
sets the winning option and reveals it, so it scores on the leaderboard. Tied
scenarios all count as correct. If the Final lineup changed after the
prediction opened, finish it instead; it does not score. Agent actions:
`open_prediction` (`about`: `final` or `scenario`, optional `points`, default 2)
and `resolve_prediction`.

## People's Choice

With **Judging** on, the **People's Choice** card opens one vote for the Final's
teams once their pitches are over (the Final is in review or completed), as
the previous quiz does. It is an unscored poll for participants (agents can
add guests with `audiences`). Members of the finalist teams cannot vote, do not
see it and get no phone alert. Results stay hidden until you close and reveal
the question; share it on the hall from the run. Agent action:
`open_peoples_choice`.

## Audience questions

In **Audience questions**, the Organizer enables submissions for participants,
guests or both. New submissions are private to the author and Organizer until
approved. The Organizer can approve, remove or answer a question; attendees can
support approved questions once per participant account or guest browser
session and remove their support. Text may
be shown to others after approval, so do not submit private information.
The Organizer can filter the moderation queue by status or search its text.
If the same attendee sends identical text again, the app returns the original
receipt while that question is pending, published, answered or combined. Questions
from different attendees remain separate and private unless individually approved.
The Organizer may combine a pending duplicate with a published question and
restore it for review later. Combining does not transfer or invent support
votes. The original author can follow a link while the related question is
published; their original wording remains private.

## Surveys and session ratings

A **survey** is self-paced. While its run is open, each attendee in its
audiences sees every question on one page and sends all answers together, once.
Question types are single or multiple choice, true or false, a 1 to 5 rating,
a 0 to 10 score and free text; any survey question can be marked required.
Surveys are unscored and never appear on the hall display. Finish the run to
close the survey. When you start a survey you can also give a number of
minutes (1 to 10080, agent field `minutes` on `open_run` or
`open_session_rating`); attendees then see when it closes and can no longer
send answers after that time. Finish the run afterwards as usual.

Participants' phones that allow alerts get one when a quiz or poll question
opens or is sent again, and when a survey or session rating opens, as they did
for the previous quiz and audience questions. Guest-only activities send no
alert. An alert that fails never stops the activity.

### Copying the previous quiz

Under **Previous quiz and audience history**, **Copy quiz questions** (agent
action `copy_quiz_bank`) copies the previous quiz's questions, with your edits,
into two drafts: *Copied quiz questions* for those with a correct answer and
*Copied quiz polls* for the rest. Nothing is published or opened, and the
previous quiz, its answers and its scores stay where they are. It can be done
once per event workspace.

A **session rating** is a survey linked to one agenda item. Choose **Rate this
session** (agent action `open_session_rating` with the agenda item id): the hub
reuses that session's rating survey, or creates and publishes a standard one
with a required 1 to 5 rating and an optional comment, and opens it for
participants and guests. Ratings roll up per session across every run.

Staff see how many people answered. Distributions, averages and the net
promoter score (percentage of 9 and 10 scores minus percentage of 0 to 6
scores) appear only once five people have answered that question. Free-text
answers are never shown on the desk. Admins and Organizers can download one
survey's answers as anonymous rows from
`/api/desk/engagement/survey.csv?run_id=<run>`; the file has no names,
accounts or devices. Polls can also use the 0 to 10 score as a live question.

## Optional AI suggestions

AI drafting is separately disabled and requires an authorized gateway consumer.
When configured, an Organizer can supply text, explicitly agree to send it to
the gateway, and request up to five suggested single-choice questions. The
review screen shows source excerpts. Suggestions are not saved or published
automatically; verify the content and answers before saving. See the
[AI adoption record](ai-workflows/adoption.md) for limits and remaining gates.

## Agent access

Authorized agents can read `engagement.state` and propose `engagement.control`
actions with separate read/write grants. The agent must prepare and confirm
the exact action and workspace, then use the receipt to reconcile retries.
The agent cannot publish or reveal merely by drafting a suggestion. See the
[agent guide](AGENT-GUIDE.md) for connection and authorization details.
