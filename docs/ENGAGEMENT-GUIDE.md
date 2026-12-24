# Engagement guide

This guide describes the experimental version behind `EVENTMARSHAL_ENGAGEMENT_V2`.
Keep the flag off for production until the release checks in
[the implementation plan](ENGAGEMENT-IMPLEMENTATION-PLAN.md) pass.

## Organizer

Open **Event Operations → Engagement**. It replaces the separate Quiz and Audience
questions entries and has three tabs:

- **Prepare** holds every quiz, poll and survey you have written.
- **Run** shows what is live, what can start next, audience questions, session
  ratings, predictions and People's Choice.
- **Results** has the quiz leaderboard, session ratings and finished activities.

Quizzes follow the **Quiz** switch in **Admin → Event basics**; polls, surveys,
session ratings and audience questions follow **Audience engagement**. Close an
open question or survey before turning its switch off. Existing results remain.
The switches are separate from the deployment feature flag.

### Prepare

1. Choose **New quiz**, **New poll** or **New survey**, or **Import questions**.
2. Write each question and its answers, and tick the correct answer in a quiz.
   Pasting several lines into an answer fills several answers. A quiz question
   gives 1 to 100 points; the default is one. The optional explanation is shown
   with the revealed answer. The phone preview follows what you type and sends
   nothing. The editor warns when a question takes longer to read than its time.
3. Under **Timing and audience**, choose who can take part and who sends the
   questions: **I send each one** (the default) or **Autopilot**. Set the time for
   each question; a single question can have its own time.
4. **Save draft** keeps your work. **Save and make ready** also makes this version
   available to start. Later edits do not change a version that is ready or live
   until you choose **Use the edits**.

**Import questions** reads a pasted list, a CSV file or a text file without AI.
Mark the correct answer with `*` or a line such as `Answer: B`. You review the
questions and untick any you do not want before they reach the draft.

### Run

1. Choose **Start** on a ready activity. Nothing is sent yet.
2. **Send first question** sends one question with the time shown under **Up next**.
   While it is open you can pause it, add 15 seconds or close it. Then show the
   answer, or choose **Show the answer when time ends** before sending. Timed
   answers close on the server deadline even when no browser is open. Attendees
   cannot answer while a question is paused.
3. **Start Autopilot** (or **Use Autopilot**) sends the remaining questions one after
   another: each opens, closes, shows its answer, waits and moves on. It can begin
   now or at a set time today, which can be filled in from an agenda session. The
   start time does not move when the agenda changes. The timing runs on the server,
   so the organizer's browser can be closed. **Pause**, **End now**, **Next question
   now** and **Take over** are always available; sending or closing a question
   yourself also takes over.
4. **Show on the hall screen** gives the question the whole hall screen, in the
   event's screen design. While it is open the hall shows the question, its choices
   and the countdown, never which choice is correct. After you show the answer it
   marks the correct choice and adds the explanation, and the result bars once
   there are enough answers to keep people anonymous.
   Turning it off restores the previous hall scene.
5. **Send again** reopens a closed question whose answer has not been shown. People
   who answered keep their original answer. The answer count is always visible;
   the breakdown appears from five answers.
6. **Finish activity** ends it and moves it to Results. Show any answer you intend to
   show first; a finished activity cannot be continued. **Download results** gives
   totals only: no individual answers, and formula-like text is prefixed.

When the new runner is enabled, new sends through the old Quiz and Audience
controls are blocked. Existing history remains available, and an existing
legacy prompt must close before a new Engagement question opens. All
instances must run the same version and flag; mixed-version rollout is not
qualified.

**Prepare → Bring in older questions → Find older question packs** shows a read-only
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

When Engagement is enabled, an Admin may give a named staff account the
**Engagement Operator** dashboard. Staff grants are shared between Live and
Rehearsal; the Admin must confirm shared-role changes from Rehearsal. Revoking
the grant signs the account out. Each person should use their own account.

The operator opens **Engagement Operator**, starts a ready
activity, chooses a duration or leaves it untimed, and sends questions
one at a time. The console shows the active question, response count and an
indicative countdown. The server controls the deadline. The operator can pause,
resume, add time, close, resend and reveal a question, and separately choose
whether to share it with the hall. Finishing ends the run permanently; reveal
any intended results first. Automatic reveal is not offered in this console. When
Autopilot is running, the operator can pause it, move on or take over.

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

A ready quiz can also run as a self-paced set, as the previous quiz's
warm-up and post-test did. Choose **Start**, then **Warm-up**, to open every question at once
(it closes after a number of minutes, five by default); the warm-up never
scores. After it is finished, **Post-test** opens the same quiz again;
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

In **Run → Questions from the audience**, the Organizer enables submissions for participants,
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
opens or is sent again, and when a survey or session rating opens. On Autopilot,
only the first question sends an alert, and only when you start it now. A round
that begins at a set time sends none, so announce it. Guest-only activities send no
alert. An alert that fails never stops the activity.

### Copying the previous quiz

Under **Prepare → Bring in older questions**, **Copy quiz questions** (agent
action `copy_quiz_bank`) copies the previous quiz's questions, with your edits,
into two drafts: *Copied quiz questions* for those with a correct answer and
*Copied quiz polls* for the rest. Nothing is published or opened, and the
previous quiz, its answers and its scores stay where they are. It can be done
once per event workspace.

A **session rating** is a survey linked to one agenda item. Choose the session under
**Run → Rate a session** (agent action `open_session_rating` with the agenda item id): the hub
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

AI drafting needs an AI connection ([AI-CONNECTION.md](AI-CONNECTION.md)).
When one is set up, **Import questions** also offers **Transcript**, which finds the
questions that were asked in a transcript, and **Write new ones**, which proposes
questions about a text. The Organizer pastes the text or chooses a file (including
VTT and SRT subtitles), explicitly agrees to send it to the connected AI service and asks for up
to 20 questions. Each suggestion shows the excerpt it is based on; suggestions
without a matching excerpt are left out. Nothing is saved, made ready or sent
automatically; check every question and answer before saving. See the
[AI adoption record](ai-workflows/adoption.md) for limits and remaining gates.

## Agent access

Authorized agents can read `engagement.state` and propose `engagement.control`
actions with separate read/write grants. The agent must prepare and confirm
the exact action and workspace, then use the receipt to reconcile retries.
The agent cannot publish or reveal merely by drafting a suggestion. See the
[agent guide](AGENT-GUIDE.md) for connection and authorization details.
