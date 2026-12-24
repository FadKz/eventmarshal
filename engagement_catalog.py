"""Event-owned activity drafts and immutable published versions.

This is an internal domain primitive and persistence adapter. Callers must
authorize and audit actors before exposing it; it is not a public API or live
runner.
"""
from copy import deepcopy
import csv
from fractions import Fraction
from datetime import datetime, timezone
import io
import json
import hashlib
import math
import os
import re
import statistics
import time
from uuid import uuid4
from urllib.parse import parse_qs, urlparse
import database

KEY = 'engagement_catalog_v1'
RECEIPTS_KEY = 'engagement_receipts_v1'
DESK = '/api/desk/engagement'
ADMIN_SETTINGS = '/api/admin/engagement-settings'
LEGACY_PREVIEW = '/api/desk/engagement/legacy-preview'
ANALYTICS_CSV = '/api/desk/engagement/analytics.csv'
PLAYER = '/api/participant/engagement'
SHARED_PLAYER = '/api/engagement/player'
QUESTIONS = '/api/engagement/questions'
SURVEY_CSV = '/api/desk/engagement/survey.csv'
KINDS = ('quiz', 'poll', 'survey')
# Quizzes belong to the Quiz module; everything else to Audience engagement.
KIND_MODULE = {'quiz': 'quiz', 'poll': 'engagement', 'survey': 'engagement'}
NPS_LABELS = [str(score) for score in range(11)]
SESSION_RATING_QUESTIONS = (
    {'type': 'rating', 'prompt': 'How would you rate this session?', 'required': True},
    {'type': 'text', 'prompt': 'Anything you would like the speaker to know?'},
)
PAYLOAD_FIELDS = {
    'save': ({'id','title','kind','questions','audiences','description','agenda_item_id','plan'}, {'title','kind','questions'}),
    'publish': ({'activity_id'}, {'activity_id'}),
    'archive_draft': ({'activity_id','archive'}, {'activity_id','archive'}),
    'open_run': ({'activity_id','version','minutes','test'}, {'activity_id','version'}),
    'finish_run': ({'run_id'}, {'run_id'}),
    'open_question': ({'run_id','question_id','duration','auto_reveal'}, {'run_id','question_id'}),
    'close_question': ({'run_id','step'}, {'run_id'}),
    'pause_question': ({'run_id','step'}, {'run_id'}),
    'resume_question': ({'run_id'}, {'run_id'}),
    'extend_question': ({'run_id','seconds','step'}, {'run_id','seconds'}),
    'reveal_question': ({'run_id'}, {'run_id'}),
    'resend_question': ({'run_id','duration','auto_reveal'}, {'run_id'}),
    'share_hall': ({'run_id','share'}, {'run_id','share'}),
    'start_autopilot': ({'run_id','at','hall'}, {'run_id'}),
    'skip_question': ({'run_id','step'}, {'run_id'}),
    'stop_autopilot': ({'run_id'}, {'run_id'}),
    'configure_questions': ({'participants','guests'}, {'participants','guests'}),
    'moderate_question': ({'id','decision','answer'}, {'id','decision'}),
    'merge_question': ({'id','target_id'}, {'id','target_id'}),
    'copy_legacy_pack': ({'pack_id','source_digest'}, {'pack_id','source_digest'}),
    'open_session_rating': ({'agenda_item_id','audiences','minutes'}, {'agenda_item_id'}),
    'copy_quiz_bank': (set(), set()),
    'share_leaderboard': ({'show','prize'}, {'show'}),
    'open_peoples_choice': ({'audiences'}, set()),
    'open_prediction': ({'about','points','audiences'}, {'about'}),
    'resolve_prediction': ({'run_id'}, {'run_id'}),
}


class Conflict(ValueError):
    pass


def empty():
    return {'revision': 0, 'activities': [], 'runs': [], 'qa_settings': {'participants': False, 'guests': False}, 'qa': []}


def _revision(state, expected):
    if type(expected) is not int or expected != state['revision']:
        raise Conflict('Activity catalog changed. Reload and try again.')


def _text(value, maximum, field):
    if not isinstance(value, str) or not value.strip() or len(value) > maximum:
        raise ValueError(f'Enter {field} with at most {maximum} characters.')
    try:
        value.encode('utf-8')
    except UnicodeEncodeError:
        raise ValueError(f'Enter valid text for {field}.') from None
    return value.strip()


def _activity(state, activity_id):
    result = next((a for a in state['activities'] if a['id'] == activity_id), None)
    if result is None:
        raise Conflict('Activity does not exist in this workspace.')
    return result


# How long a question may stay open, and how long its answer stays up before
# the next one, when the server sends the questions itself.
QUESTION_SECONDS = (5, 3600)
PAUSE_SECONDS = (3, 300)
GET_READY_SECONDS = 3
SCHEDULE_AHEAD = 7 * 24 * 3600
DEFAULT_PLAN = {'mode': 'manual', 'seconds': 20, 'reveal': False, 'pause': 8}


def _seconds(value, field, low, high):
    if type(value) is not int or not low <= value <= high:
        raise ValueError(f'Choose a {field} from {low} to {high} seconds.')
    return value


def _plan(plan, kind):
    """The sending plan of a quiz or poll: who sends, how long, when to reveal."""
    if kind == 'survey':
        raise ValueError('Surveys are self-paced, so they have no sending plan.')
    if not isinstance(plan, dict) or set(plan) - set(DEFAULT_PLAN):
        raise ValueError('Use the supported plan fields.')
    plan = {**DEFAULT_PLAN, **plan}
    if plan['mode'] not in ('manual', 'autopilot'):
        raise ValueError('Choose manual sending or autopilot.')
    if type(plan['reveal']) is not bool:
        raise ValueError('Choose whether answers are revealed when time ends.')
    if plan['seconds'] is None and (plan['mode'] == 'autopilot' or plan['reveal']):
        raise ValueError('Autopilot and automatic reveal need a time per question.')
    if plan['seconds'] is not None:
        _seconds(plan['seconds'], 'time per question', *QUESTION_SECONDS)
    _seconds(plan['pause'], 'results pause', *PAUSE_SECONDS)
    return plan


def save_draft(state, payload, *, expected_revision):
    _revision(state, expected_revision)
    if not isinstance(payload, dict) or set(payload) - {'id', 'title', 'kind', 'questions', 'audiences', 'description', 'agenda_item_id', 'plan'}:
        raise ValueError('Use the supported activity fields.')
    title = _text(payload.get('title'), 120, 'an activity title')
    kind = payload.get('kind')
    if not isinstance(kind, str) or kind not in KINDS:
        raise ValueError('Choose a quiz, poll or survey.')
    agenda_item_id = payload.get('agenda_item_id')
    if agenda_item_id is not None and (kind != 'survey' or not isinstance(agenda_item_id, str)
                                       or not re.fullmatch(r'[0-9a-f]{32}', agenda_item_id)):
        raise ValueError('Only a survey can be linked to an agenda session.')
    prior = _activity(state, payload['id']) if 'id' in payload else None
    if prior and prior.get('archived'):
        raise Conflict('Restore this draft before editing it.')
    description = payload.get('description', prior['draft'].get('description', '') if prior else '')
    if not isinstance(description, str) or len(description) > 500:
        raise ValueError('Enter a valid activity description.')
    description = _text(description, 500, 'an activity description') if description.strip() else ''
    audiences = payload.get('audiences', prior['draft'].get('audiences', ['participant']) if prior else ['participant'])
    if (not isinstance(audiences, list) or not audiences or
            any(not isinstance(audience, str) or audience not in ('participant', 'guest') for audience in audiences) or
            len(set(audiences)) != len(audiences)):
        raise ValueError('Choose the allowed audiences for this activity.')
    questions = payload.get('questions')
    if not isinstance(questions, list) or not 1 <= len(questions) <= 100:
        raise ValueError('Include between 1 and 100 questions.')
    previous_ids = {q['id'] for q in prior['draft']['questions']} if prior else set()
    seen_ids = set()
    clean = []
    for question in questions:
        if not isinstance(question, dict) or set(question) - {'id', 'prompt', 'type', 'options', 'correct', 'evidence', 'points', 'explanation', 'required', 'seconds'}:
            raise ValueError('Use the supported question fields.')
        question_id = question.get('id')
        if question_id is not None and (not isinstance(question_id, str) or question_id not in previous_ids or question_id in seen_ids):
            raise ValueError('Keep existing question IDs and omit IDs for new questions.')
        question_id = question_id or uuid4().hex
        seen_ids.add(question_id)
        question_type = question.get('type')
        if not isinstance(question_type, str) or question_type not in {'single', 'multi', 'true_false', 'rating', 'nps', 'text'}:
            raise ValueError('Choose a supported question type.')
        prompt = _text(question.get('prompt'), 500, 'a question')
        if question_type == 'true_false':
            if question.get('options', ['True', 'False']) != ['True', 'False']:
                raise ValueError('True or false options cannot be changed.')
            choices = ['True', 'False']
        elif question_type in {'single', 'multi'}:
            options = question.get('options')
            if not isinstance(options, list) or not 2 <= len(options) <= 8:
                raise ValueError('Include between 2 and 8 answer options.')
            choices = [_text(option, 150, 'an answer option') for option in options]
        else:
            if question.get('options', []) != [] or kind == 'quiz':
                raise ValueError('Rating, 0 to 10 and text questions are unscored.')
            choices = []
        correct = question.get('correct', [])
        if not isinstance(correct, list) or any(type(i) is not int or i < 0 or i >= len(choices) for i in correct):
            raise ValueError('Choose a valid correct answer.')
        if len(set(correct)) != len(correct) or (kind == 'quiz' and
                (not correct or (question_type != 'multi' and len(correct) != 1))) or (kind != 'quiz' and correct):
            raise ValueError('Choose the correct answers for a quiz; polls and surveys are unscored.')
        item = {'id': question_id, 'type': question_type, 'prompt': prompt, 'options': choices, 'correct': sorted(correct)}
        points = question.get('points', 1 if kind == 'quiz' else 0)
        if type(points) is not int or (kind == 'quiz' and not 1 <= points <= 100) or (kind != 'quiz' and points != 0):
            raise ValueError('Choose 1 to 100 points for a quiz question; polls and surveys are unscored.')
        if kind == 'quiz':
            item['points'] = points
        required = question.get('required', False)
        if type(required) is not bool or (required and kind != 'survey'):
            raise ValueError('Only survey questions can be required.')
        if kind == 'survey':
            item['required'] = required
        explanation = question.get('explanation', '')
        if not isinstance(explanation, str) or len(explanation) > 1000:
            raise ValueError('Enter a valid explanation of at most 1000 characters.')
        if explanation.strip():
            item['explanation'] = _text(explanation, 1000, 'an explanation')
        if question.get('seconds') is not None:
            if kind == 'survey':
                raise ValueError('Surveys are self-paced, so their questions have no timer.')
            item['seconds'] = _seconds(question['seconds'], 'question time', *QUESTION_SECONDS)
        if question.get('evidence'):
            item['evidence'] = _text(question['evidence'], 500, 'source evidence')
        elif 'evidence' in question and not isinstance(question['evidence'], str):
            raise ValueError('Enter valid source evidence.')
        clean.append(item)
    draft = {'id': prior['id'] if prior else uuid4().hex, 'title': title, 'kind': kind, 'description':description,
             'audiences': list(audiences), 'questions': clean}
    if agenda_item_id:
        draft['agenda_item_id'] = agenda_item_id
    plan = payload['plan'] if 'plan' in payload else (prior['draft'].get('plan') if prior and prior['draft']['kind'] == kind else None)
    if plan is not None:
        draft['plan'] = _plan(plan, kind)
    if prior and prior['draft'].get('peoples_choice'):
        # Finalist teams stay unable to vote in an edited People's Choice.
        draft['peoples_choice'] = deepcopy(prior['draft']['peoples_choice'])
    if prior:
        prior['draft'] = draft
    else:
        state['activities'].append({'id': draft['id'], 'draft': draft, 'versions': []})
    state['revision'] += 1
    return deepcopy(draft)


def publish(state, activity_id, *, expected_revision):
    _revision(state, expected_revision)
    activity = _activity(state, activity_id)
    if activity.get('archived'):
        raise Conflict('Restore this draft before publishing it.')
    version = {'version': len(activity['versions']) + 1, 'snapshot': deepcopy(activity['draft'])}
    activity['versions'].append(version)
    state['revision'] += 1
    return deepcopy(version)


def archive_draft(state, activity_id, archive, *, expected_revision):
    _revision(state, expected_revision)
    if type(archive) is not bool:
        raise ValueError('Choose whether to archive the draft.')
    activity = _activity(state, activity_id)
    if activity['versions']:
        raise Conflict('Published history cannot be archived as a draft.')
    if bool(activity.get('archived')) == archive:
        raise Conflict('The draft is already in that state.')
    activity['archived'] = archive
    state['revision'] += 1
    return {'id':activity_id, 'archived':archive}


def open_run(state, activity_id, version_number, *, expected_revision, minutes=None, test=None):
    _revision(state, expected_revision)
    if minutes is not None and (type(minutes) is not int or not 1 <= minutes <= 10080):
        raise ValueError('Choose 1 to 10080 minutes, or leave the survey open until you close it.')
    activity = _activity(state, activity_id)
    version = next((v for v in activity['versions'] if type(version_number) is int and v['version'] == version_number), None)
    if version is None:
        raise Conflict('Choose a published activity version.')
    if test is not None:
        if test not in TESTS or version['snapshot']['kind'] != 'quiz':
            raise ValueError('Only a quiz runs as a warm-up or post-test set.')
        if any(run['activity_id'] == activity_id and run.get('test') and run['status'] == 'open' for run in state['runs']):
            raise Conflict('Finish the open warm-up or post-test of this quiz first.')
        if test == 'post' and not any(run['activity_id'] == activity_id and run.get('test') == 'warmup'
                                      and run['status'] != 'open' for run in state['runs']):
            raise Conflict('Run and finish the warm-up of this quiz before the post-test.')
    if minutes is not None and version['snapshot']['kind'] != 'survey' and test is None:
        raise ValueError('Only a survey or a quiz set closes on its own; close live questions from the run.')
    run = {'id': uuid4().hex, 'activity_id': activity_id, 'version': version_number,
           'status': 'open', 'snapshot': deepcopy(version['snapshot'])}
    if test is not None:
        run['test'] = test
    if minutes is not None:
        run['closes_at'] = time.time() + minutes * 60
    state['runs'].append(run)
    state['revision'] += 1
    return deepcopy(run)


def _find_run(state, run_id):
    run = next((item for item in state['runs'] if item['id'] == run_id), None)
    if not run:
        raise Conflict('Choose an activity run.')
    return run


def _run(state, run_id):
    run = _find_run(state, run_id)
    if run['status'] != 'open':
        raise Conflict('Choose an open activity run.')
    return run


def finish_run(state, run_id, *, expected_revision):
    _revision(state, expected_revision)
    run = _run(state, run_id)
    _settle(run)
    if (run.get('delivery') or {}).get('status') in {'open', 'paused'}:
        raise Conflict('Close the current question before finishing this run.')
    _take_over(run)
    run['status'] = 'completed'
    run['hall_shared'] = False
    run['completed_at'] = time.time()
    state['revision'] += 1
    return deepcopy(run)


def _delivery_status(delivery, now=None):
    now = time.time() if now is None else now
    if delivery.get('status') == 'open' and delivery.get('ends_at') is not None and now >= delivery['ends_at']:
        return 'revealed' if delivery.get('auto_reveal') else 'closed'
    return delivery.get('status')


def _settle(run, now=None):
    delivery = run.get('delivery') or {}
    status = _delivery_status(delivery, now)
    if delivery.get('status') == 'open' and status != 'open':
        delivery['status'] = status
        delivery['closed_at'] = delivery['ends_at']
        if delivery['status'] == 'revealed':
            delivery['revealed_at'] = delivery['ends_at']


def _autopilot_on(run):
    """Whether the server still has questions to send by itself in this run."""
    pilot = run.get('autopilot') or {}
    return run.get('status') == 'open' and pilot.get('status') in {'running', 'paused'} and bool(pilot.get('queue'))


def _advance(run, now=None):
    """Bring an autopilot run up to date.

    Every step's delivery ID, opening and closing time is fixed when the
    autopilot starts, so this gives the same result whoever reads first and
    however late: no browser or background worker has to stay awake, and a
    read never needs to be saved.
    """
    if not _autopilot_on(run) or run['autopilot']['status'] != 'running':
        return
    now = time.time() if now is None else now
    queue = run['autopilot']['queue']
    while queue and queue[0]['opens_at'] <= now:
        step = queue.pop(0)
        if run.get('delivery'):
            _settle(run, now)
            run.setdefault('deliveries', []).append(run['delivery'])
        run['delivery'] = {'id': step['id'], 'question_id': step['question_id'], 'status': 'open', 'auto_reveal': True,
                           'opened_at': step['opens_at'], 'ends_at': step['ends_at']}
        run.setdefault('delivered_question_ids', []).append(step['question_id'])
        run['active_question_id'] = step['question_id']
    if not queue:
        run['autopilot'] = {'status': 'done', 'queue': []}


def _tick(state, now=None):
    started = []
    for run in state.get('runs', []):
        if run.get('autopilot'):
            sent, queue = len(run.get('delivered_question_ids', [])), run['autopilot'].get('queue')
            opens = queue[0]['opens_at'] if queue else 0
            _advance(run, now)
            if run.get('hall_on_start') and len(run.get('delivered_question_ids', [])) > sent:
                run.pop('hall_on_start')
                started.append((opens, run))
    # When several rounds began since the last write, the latest one has the hall.
    for _, run in sorted(started, key=lambda item: item[0]):
        _show_on_hall(state, run)
    return state


def step_of(run):
    """Name the moment a run is at, so a control can say which one it was meant for."""
    delivery = run.get('delivery') or {}
    return f"{delivery['id']}:{_delivery_status(delivery)}" if delivery else 'none'


def _same_step(state, payload):
    """Autopilot moves on between reading a page and pressing a button. Refuse a
    control that was meant for a question that is no longer the current one."""
    run = _run(state, payload.get('run_id'))
    if payload.get('step') is None:
        if run.get('autopilot'):
            raise ValueError('Autopilot is used here. Include the step this action is meant for.')
    elif payload['step'] != step_of(run):
        raise Conflict('This activity has just moved on. Check what is showing now, then try again.')


def _show_on_hall(state, run):
    for item in state['runs']:
        item['hall_shared'] = False
    state['board'] = None
    run['hall_shared'] = True


def _shift(run, seconds):
    for step in (run.get('autopilot') or {}).get('queue', []):
        step['opens_at'] += seconds
        step['ends_at'] += seconds


def _take_over(run):
    """A host who sends or closes a question by hand is back in control."""
    if _autopilot_on(run):
        run['autopilot'] = {'status': 'stopped', 'queue': []}
        run.pop('hall_on_start', None)


def _keep_apart(state, run_id, starts, ends):
    """Attendees see one live question at a time. Refuse to occupy starts to ends
    (None: until closed by hand) when another run has or will have a question open."""
    for item in state['runs']:
        if item['id'] == run_id or item.get('status') != 'open':
            continue
        delivery = item.get('delivery') or {}
        if _delivery_status(delivery) in {'open', 'paused'} and (delivery.get('ends_at') is None or starts < delivery['ends_at']):
            raise Conflict(f"Close the other active question first, in “{item['snapshot']['title']}”.")
        if _autopilot_on(item) and item['autopilot']['status'] == 'running':
            queue = item['autopilot']['queue']
            if (ends is None or queue[0]['opens_at'] < ends) and starts < queue[-1]['ends_at']:
                raise Conflict(f"“{item['snapshot']['title']}” sends its questions by itself during that time. "
                               'Stop it, or choose another time or a shorter one.')


def start_autopilot(state, run_id, *, expected_revision, at=None, hall=False):
    """Send every question that has not been sent yet on the planned timers,
    now or from a set time."""
    _revision(state, expected_revision)
    if type(hall) is not bool:
        raise ValueError('Choose whether to show the questions on the hall display.')
    now = time.time()
    if at is not None and (type(at) not in (int, float) or not now < at <= now + SCHEDULE_AHEAD):
        raise ValueError('Choose a start time in the next 7 days.')
    run = _run(state, run_id)
    _live_paced(run)
    if run['snapshot'].get('prediction') or run['snapshot'].get('peoples_choice'):
        raise Conflict('Send this vote by hand; it closes when the host says so.')
    if _autopilot_on(run):
        raise Conflict('This activity is already sending its questions by itself.')
    for item in state['runs']:
        _settle(item, now)
    if any(item['status'] == 'open' and (item.get('delivery') or {}).get('status') in {'open', 'paused'}
           and (at is None or item['id'] == run_id or item['delivery'].get('ends_at') is None or item['delivery']['ends_at'] > at)
           for item in state['runs']):
        raise Conflict('Close the current question first.')
    plan = {**DEFAULT_PLAN, **run['snapshot'].get('plan', {})}
    sent = run.get('delivered_question_ids', [])
    queue, opens = [], at if at is not None else now + GET_READY_SECONDS
    for question in run['snapshot']['questions']:
        if question['id'] in sent:
            continue
        ends = opens + (question.get('seconds') or plan['seconds'] or DEFAULT_PLAN['seconds'])
        queue.append({'id': uuid4().hex, 'question_id': question['id'], 'opens_at': opens, 'ends_at': ends})
        opens = ends + plan['pause']
    if not queue:
        raise Conflict('Every question in this activity has been sent.')
    _keep_apart(state, run_id, queue[0]['opens_at'], queue[-1]['ends_at'])
    run['autopilot'] = {'status': 'running', 'queue': queue, 'pause': plan['pause'], **({'starts_at': at} if at is not None else {})}
    run.pop('hall_on_start', None)
    if hall:
        # The hall keeps what it shows until the first question opens.
        run['hall_on_start'] = True
    state['revision'] += 1
    return deepcopy(run)


def skip_question(state, run_id, *, expected_revision):
    """Autopilot: end the open question now, or go straight to the next one."""
    _revision(state, expected_revision)
    run = _run(state, run_id)
    now = time.time()
    _settle(run, now)
    pilot = run.get('autopilot') or {}
    delivery = run.get('delivery') or {}
    if pilot.get('status') == 'paused':
        raise Conflict('Resume before moving on.')
    if pilot.get('status') not in {'running', 'done'} or (not pilot.get('queue') and delivery.get('status') != 'open'):
        raise Conflict('There is nothing to skip.')
    live = delivery.get('status') == 'open'
    opens = now + pilot.get('pause', DEFAULT_PLAN['pause']) if live else now
    if pilot.get('queue'):
        queue = pilot['queue']
        _keep_apart(state, run_id, opens, queue[-1]['ends_at'] + opens - queue[0]['opens_at'])
    if live:
        delivery.update(status='revealed', ends_at=now, closed_at=now, revealed_at=now)
    if pilot.get('queue'):
        _shift(run, opens - pilot['queue'][0]['opens_at'])
        pilot.pop('starts_at', None)
        # A rounding error in the shift must not hold the question back.
        _tick(state, now + .001)
    state['revision'] += 1
    return deepcopy(run)


def stop_autopilot(state, run_id, *, expected_revision):
    """Hand sending back to the host. An open question keeps its own timer."""
    _revision(state, expected_revision)
    run = _run(state, run_id)
    if not _autopilot_on(run):
        raise Conflict('This activity is not sending questions by itself.')
    _take_over(run)
    state['revision'] += 1
    return deepcopy(run)


def _timing(duration, auto_reveal):
    if duration is not None and (type(duration) is not int or not 1 <= duration <= 3600):
        raise ValueError('Choose a duration from 1 to 3600 seconds, or no time limit.')
    if type(auto_reveal) is not bool or (auto_reveal and duration is None):
        raise ValueError('Automatic reveal requires a timed question.')


def _live_paced(run):
    if run['snapshot']['kind'] == 'survey':
        raise Conflict('Surveys are self-paced: attendees answer every question while the survey is open.')
    if run.get('test'):
        raise Conflict('A warm-up or post-test is self-paced: attendees answer every question while it is open.')


def open_question(state, run_id, question_id, *, expected_revision, duration=15, auto_reveal=False):
    _revision(state, expected_revision)
    run = _run(state, run_id)
    _live_paced(run)
    _timing(duration, auto_reveal)
    if not any(item['id'] == question_id for item in run['snapshot']['questions']):
        raise Conflict('Choose a question from this activity version.')
    for item in state['runs']:
        _settle(item)
    if any(item.get('status') == 'open' and item.get('delivery', {}).get('status') in {'open','paused'}
           for item in state['runs']):
        raise Conflict('Close the current question first.')
    if question_id in run.get('delivered_question_ids', []):
        raise Conflict('This question has already been delivered.')
    now = time.time()
    _keep_apart(state, run_id, now, None if duration is None else now + duration)
    _take_over(run)
    if run.get('delivery'):
        run.setdefault('deliveries', []).append(run['delivery'])
    run['delivery'] = {'id': uuid4().hex, 'question_id': question_id, 'status': 'open', 'opened_at': now, 'auto_reveal':auto_reveal,
                       'ends_at': None if duration is None else now + duration}
    run.setdefault('delivered_question_ids', []).append(question_id)
    run['active_question_id'] = question_id
    state['revision'] += 1
    return deepcopy(run)


def resend_question(state, run_id, *, expected_revision, duration=15, auto_reveal=False):
    _revision(state, expected_revision)
    run = _run(state, run_id)
    _live_paced(run)
    _timing(duration, auto_reveal)
    for item in state['runs']:
        _settle(item)
    delivery = run.get('delivery') or {}
    if delivery.get('status') != 'closed':
        raise Conflict('Close the question before resending it; revealed answers cannot be resent.')
    if any(item.get('status') == 'open' and item.get('delivery', {}).get('status') in {'open','paused'} for item in state['runs']):
        raise Conflict('Close the current question first.')
    now = time.time()
    _keep_apart(state, run_id, now, None if duration is None else now + duration)
    _take_over(run)
    run.setdefault('deliveries', []).append(delivery)
    run['delivery'] = {'id': uuid4().hex, 'question_id': run['active_question_id'], 'status': 'open', 'auto_reveal':auto_reveal,
                       'opened_at': now, 'ends_at': None if duration is None else now + duration}
    state['revision'] += 1
    return deepcopy(run)


def close_question(state, run_id, *, expected_revision):
    _revision(state, expected_revision)
    run = _run(state, run_id)
    _settle(run)
    delivery = run.get('delivery') or {}
    if delivery.get('status') not in {'open','paused'}:
        raise Conflict('There is no open question to close.')
    _take_over(run)
    delivery['status'] = 'closed'
    delivery.pop('remaining_seconds', None)
    delivery['closed_at'] = time.time()
    state['revision'] += 1
    return deepcopy(run)


def pause_question(state, run_id, *, expected_revision):
    _revision(state, expected_revision)
    run = _run(state, run_id)
    now = time.time()
    _settle(run, now)
    delivery = run.get('delivery') or {}
    if _autopilot_on(run):
        if run['autopilot']['status'] == 'paused':
            raise Conflict('This activity is already paused.')
        # The questions still to come wait too, and move on by the length of the pause.
        run['autopilot'].update(status='paused', paused_at=now)
        if delivery.get('status') != 'open':
            state['revision'] += 1
            return deepcopy(run)
    if delivery.get('status') != 'open':
        raise Conflict('Only an open question can be paused.')
    delivery['remaining_seconds'] = None if delivery['ends_at'] is None else max(0, delivery['ends_at'] - now)
    delivery['paused_at'] = now
    delivery['ends_at'] = None
    delivery['status'] = 'paused'
    state['revision'] += 1
    return deepcopy(run)


def resume_question(state, run_id, *, expected_revision):
    _revision(state, expected_revision)
    run = _run(state, run_id)
    delivery = run.get('delivery') or {}
    piloted = _autopilot_on(run) and run['autopilot']['status'] == 'paused'
    if delivery.get('status') != 'paused' and not piloted:
        raise Conflict('Only a paused question can resume.')
    if any(item['id'] != run_id and item.get('status') == 'open' and
           _delivery_status(item.get('delivery') or {}) in {'open','paused'} for item in state['runs']):
        raise Conflict('Close the other active question first.')
    now = time.time()
    if piloted:
        paused = max(0, now - run['autopilot']['paused_at'])
        _keep_apart(state, run_id, now, run['autopilot']['queue'][-1]['ends_at'] + paused)
        del run['autopilot']['paused_at']
        _shift(run, paused)
        run['autopilot']['status'] = 'running'
        if delivery.get('status') != 'paused':
            state['revision'] += 1
            return deepcopy(run)
    remaining = delivery['remaining_seconds']
    if not piloted:
        _keep_apart(state, run_id, now, None if remaining is None else now + remaining)
    del delivery['remaining_seconds']
    delivery['paused_seconds_total'] = delivery.get('paused_seconds_total', 0) + max(0, now - delivery['paused_at'])
    delivery['ends_at'] = None if remaining is None else now + remaining
    delivery['status'] = 'open'
    state['revision'] += 1
    return deepcopy(run)


def extend_question(state, run_id, seconds, *, expected_revision):
    _revision(state, expected_revision)
    if type(seconds) is not int or not 1 <= seconds <= 3600:
        raise ValueError('Choose an extension from 1 to 3600 seconds.')
    run = _run(state, run_id)
    now = time.time()
    _settle(run, now)
    delivery = run.get('delivery') or {}
    if delivery.get('status') != 'open' or delivery.get('ends_at') is None:
        raise Conflict('Only an open timed question can be extended.')
    if delivery['ends_at'] + seconds - now > 3600:
        raise ValueError('The remaining time cannot exceed 3600 seconds.')
    last = run['autopilot']['queue'][-1]['ends_at'] if _autopilot_on(run) else delivery['ends_at']
    _keep_apart(state, run_id, now, last + seconds)
    delivery['ends_at'] += seconds
    _shift(run, seconds)
    state['revision'] += 1
    return deepcopy(run)


def reveal_question(state, run_id, *, expected_revision):
    _revision(state, expected_revision)
    run = _run(state, run_id)
    _settle(run)
    delivery = run.get('delivery') or {}
    if delivery.get('status') != 'closed':
        raise Conflict('Close the question before revealing its answer.')
    if run['snapshot'].get('prediction') and not run['snapshot']['questions'][0].get('correct'):
        raise Conflict('Resolve the prediction from the results to reveal its answer.')
    delivery['status'] = 'revealed'
    delivery['revealed_at'] = time.time()
    state['revision'] += 1
    return deepcopy(run)


def share_hall(state, run_id, share, *, expected_revision):
    _revision(state, expected_revision)
    if type(share) is not bool:
        raise ValueError('Choose whether to share the question.')
    run = _run(state, run_id)
    if share and not run.get('delivery'):
        raise Conflict('Open a question before sharing it on the hall display.')
    if share:
        for item in state['runs']:
            item['hall_shared'] = False
        state['board'] = None
    run['hall_shared'] = share
    state['revision'] += 1
    return deepcopy(run)


def configure_questions(state, *, participants, guests, expected_revision):
    _revision(state, expected_revision)
    if type(participants) is not bool or type(guests) is not bool:
        raise ValueError('Choose who can submit audience questions.')
    state['qa_settings'] = {'participants': participants, 'guests': guests}
    state['revision'] += 1
    return deepcopy(state['qa_settings'])


def ask_question(state, principal, audience, text, request_id):
    if not isinstance(principal, str) or not principal or audience not in ('participant', 'guest'):
        raise PermissionError('An individual event session is required.')
    if not isinstance(request_id, str) or not re.fullmatch(r'[0-9a-f]{32}', request_id):
        raise ValueError('Provide a unique request ID.')
    text = _text(text, 500, 'a question')
    questions = state.get('qa', [])
    alias_id = state.get('qa_request_aliases', {}).get(request_id)
    previous = next((item for item in questions if item['request_id'] == request_id or item['id'] == alias_id), None)
    if previous:
        if previous['principal'] != principal or previous['text'] != text or previous['audience'] != audience:
            raise Conflict('Request ID was already used for a different question.')
        return {'id': previous['id'], 'received_at': previous['created_at']}
    settings = state.get('qa_settings', {})
    if not settings.get('participants') and not settings.get('guests'):
        raise Conflict('Audience questions are closed.')
    if not settings.get('participants' if audience == 'participant' else 'guests'):
        raise PermissionError('Audience questions are not enabled for this audience.')
    duplicate = next((item for item in questions if item['principal'] == principal and item['audience'] == audience
                      and item['text'] == text and item['status'] in {'pending', 'approved', 'answered', 'merged'}), None)
    if duplicate:
        aliases = state.setdefault('qa_request_aliases', {})
        if len(aliases) >= 5000:
            raise Conflict('Question retry limit reached. Ask the event team for help.')
        aliases[request_id] = duplicate['id']
        return {'id':duplicate['id'], 'received_at':duplicate['created_at']}
    if len(questions) >= 1000 or sum(item['principal'] == principal for item in questions) >= 5:
        raise Conflict('Question limit reached. Ask the event team for help.')
    item = {'id':uuid4().hex, 'request_id':request_id, 'principal':principal, 'audience':audience,
            'text':text, 'status':'pending', 'created_at':time.time()}
    state.setdefault('qa', []).append(item)
    return {'id':item['id'], 'received_at':item['created_at']}


def moderate_question(state, question_id, action, *, expected_revision, answer=None):
    _revision(state, expected_revision)
    question = next((item for item in state.get('qa', []) if item['id'] == question_id), None)
    if not question:
        raise Conflict('This question is no longer available.')
    if action == 'approve' and question['status'] == 'pending':
        question['status'] = 'approved'
    elif action == 'reject' and question['status'] in {'pending', 'approved', 'answered'}:
        question['status'] = 'rejected'
        question.pop('answer', None)
    elif action == 'answer' and question['status'] == 'approved':
        question['answer'] = _text(answer, 1000, 'an answer')
        question['status'] = 'answered'
    elif action == 'restore' and question['status'] == 'merged':
        question['status'] = 'pending'
        question.pop('merged_into', None)
    else:
        raise Conflict('This moderation action is unavailable for the question.')
    state['revision'] += 1
    return {'id':question['id'], 'status':question['status']}


def merge_question(state, question_id, target_id, *, expected_revision):
    """Link a private pending question to an already public one without transferring votes."""
    _revision(state, expected_revision)
    questions = state.get('qa', [])
    source = next((item for item in questions if item['id'] == question_id), None)
    target = next((item for item in questions if item['id'] == target_id), None)
    if (not source or not target or source is target or source['status'] != 'pending'
            or target['status'] not in {'approved', 'answered'}):
        raise Conflict('Combine a pending question with a published question.')
    source['status'], source['merged_into'] = 'merged', target['id']
    state['revision'] += 1
    return {'id':source['id'], 'status':'merged', 'target_id':target['id']}


def vote_question(state, question_id, principal, audience, active):
    if not isinstance(principal, str) or not principal or audience not in ('participant','guest'):
        raise PermissionError('An individual event session is required.')
    if type(active) is not bool:
        raise ValueError('Choose whether to support this question.')
    if not state.get('qa_settings', {}).get('participants' if audience == 'participant' else 'guests'):
        raise PermissionError('Audience questions are not enabled for this audience.')
    item = next((item for item in state.get('qa', []) if item['id'] == question_id), None)
    if not item or item['status'] not in {'approved','answered'}:
        raise Conflict('This question is not open for votes.')
    votes = item.setdefault('votes', [])
    if active and principal not in votes:
        votes.append(principal)
    elif not active and principal in votes:
        votes.remove(principal)
    return {'id':item['id'], 'votes':len(votes), 'upvoted':active}


def public_questions(state, *, principal=None):
    return [{**{key:item[key] for key in ('id','text','status','answer','created_at') if key in item},
             'votes':len(item.get('votes', [])), 'upvoted':bool(principal and principal in item.get('votes', []))}
            for item in state.get('qa', []) if item['status'] in {'approved','answered'}]


def _choice(question, choice):
    """Validate one answer and return it in its stored form."""
    question_type = question['type']
    if question_type in {'single', 'true_false'}:
        if type(choice) is not int or not 0 <= choice < len(question['options']):
            raise ValueError('Choose a valid answer.')
    elif question_type == 'multi':
        if (not isinstance(choice, list) or not choice or
                any(type(item) is not int or not 0 <= item < len(question['options']) for item in choice) or
                len(set(choice)) != len(choice)):
            raise ValueError('Choose valid, distinct answers.')
        choice = sorted(choice)
    elif question_type == 'rating':
        if type(choice) is not int or not 1 <= choice <= 5:
            raise ValueError('Choose a rating from 1 to 5.')
    elif question_type == 'nps':
        if type(choice) is not int or not 0 <= choice <= 10:
            raise ValueError('Choose a score from 0 to 10.')
    elif question_type == 'text':
        choice = _text(choice, 1000, 'an answer')
    else:
        raise ValueError('Unsupported question type.')
    return choice


def submit_answer(state, run_id, delivery_id, principal, choice):
    """Record one answer per authenticated principal and delivery.

    The caller must authenticate the principal and persist under the same lock
    as organizer commands. An identical retry returns the original receipt.
    """
    if not isinstance(principal, str) or not principal:
        raise PermissionError('An individual session is required.')
    run = _find_run(state, run_id)
    delivery = run.get('delivery') or {}
    deliveries = [*run.get('deliveries', []), delivery]
    requested = next((item for item in deliveries if item.get('id') == delivery_id), None)
    if not requested:
        raise Conflict('This question is no longer active.')
    question = next(q for q in run['snapshot']['questions'] if q['id'] == requested['question_id'])
    choice = _choice(question, choice)
    prior_ids = [item['id'] for item in deliveries if item.get('question_id') == requested['question_id']]
    previous = next((run.get('responses', {}).get(item_id, {}).get(principal) for item_id in prior_ids
                     if principal in run.get('responses', {}).get(item_id, {})), None)
    if previous:
        if previous['choice'] != choice:
            raise Conflict('Your answer has already been submitted.')
        return deepcopy(previous['receipt'])
    if run['status'] != 'open':
        raise Conflict('This activity has finished.')
    if delivery.get('id') != delivery_id:
        raise Conflict('This question is no longer active.')
    now = time.time()
    if delivery.get('status') != 'open' or (delivery['ends_at'] is not None and now >= delivery['ends_at']):
        raise Conflict('This question is closed.')
    receipt = {'id': uuid4().hex, 'delivery_id': delivery_id, 'received_at': now}
    elapsed = max(0, now - delivery['opened_at'] - delivery.get('paused_seconds_total', 0))
    run.setdefault('responses', {}).setdefault(delivery_id, {})[principal] = {'choice': choice, 'receipt': receipt, 'elapsed_seconds':elapsed}
    return deepcopy(receipt)


def player_view(run, *, principal=None):
    delivery = deepcopy(run.get('delivery'))
    if delivery:
        _settle({'delivery':delivery})
    snapshot = deepcopy(run['snapshot'])
    snapshot.pop('plan', None)
    snapshot['questions'] = [question for question in snapshot['questions']
                             if run['status'] == 'open' and question['id'] == run.get('active_question_id')]
    for question in snapshot['questions']:
        question.pop('evidence', None)
        question.pop('seconds', None)
        if (delivery or {}).get('status') != 'revealed':
            question.pop('correct', None)
            question.pop('explanation', None)
    view = {**snapshot, 'id': run['id'], 'activity_id': run['activity_id'], 'status': run['status'],
            'delivery': delivery}
    if snapshot['questions']:
        ordered = run['snapshot']['questions']
        position = next(index + 1 for index, question in enumerate(ordered)
                        if question['id'] == run['active_question_id'])
        view['progress'] = {'position':position, 'total':len(ordered)}
    delivery = delivery or {}
    if principal and delivery.get('status') == 'revealed' and snapshot['kind'] == 'quiz' and snapshot['questions']:
        ids = [item['id'] for item in [*run.get('deliveries', []), delivery] if item.get('question_id') == run['active_question_id']]
        response = next((run.get('responses', {}).get(item_id, {}).get(principal) for item_id in ids
                         if principal in run.get('responses', {}).get(item_id, {})), None)
        if response:
            question = snapshot['questions'][0]
            selected = response['choice'] if isinstance(response['choice'], list) else [response['choice']]
            points = question.get('points', 1)
            view['result'] = {'earned': points if _answer_correct(question, selected) else 0, 'available': points}
    return view


def player_score(state, principal, audience):
    """Score only explicitly revealed quiz questions available to this audience."""
    earned = available = 0
    now = time.time()
    for run in state['runs']:
        snapshot = run['snapshot']
        if snapshot['kind'] != 'quiz' or audience not in snapshot.get('audiences', ['participant']):
            continue
        deliveries = [*run.get('deliveries', []), *([run['delivery']] if run.get('delivery') else [])]
        released = {item['question_id'] for item in deliveries if _delivery_status(item, now) == 'revealed'}
        for question in snapshot['questions']:
            if question['id'] not in released:
                continue
            points = question.get('points', 1)
            available += points
            response = next((run.get('responses', {}).get(item['id'], {}).get(principal) for item in deliveries
                             if item.get('question_id') == question['id'] and
                             principal in run.get('responses', {}).get(item['id'], {})), None)
            if response:
                selected = response['choice'] if isinstance(response['choice'], list) else [response['choice']]
                earned += points if _answer_correct(question, selected) else 0
    for run in state['runs']:
        if run.get('test') and audience in run['snapshot'].get('audiences', ['participant']):
            points, scores = set_scores(run)
            available += points
            earned += scores.get(principal, 0)
    return {'earned':earned, 'available':available} if available else None


# ── quiz leaderboard ───────────────────────────────────────────────────
# As in the previous quiz: participants (never guests) who answered a quiz
# question are ranked by points from revealed questions, ties share a rank and
# are listed by name, and the hall shows first name and last initial only.
BOARD_KINDS = ('standings', 'champion')
# A quiz can also run as a self-paced set: a warm-up that never scores and a
# post-test of the same quiz that does, so the event sees what people learned.
TESTS = ('warmup', 'post')


def self_paced(run):
    return run['snapshot']['kind'] == 'survey' or run.get('test') in TESTS


def set_scores(run):
    """(points available, points per principal) of a finished post-test."""
    if run.get('test') != 'post' or run['status'] == 'open':
        return 0, {}
    questions = {question['id']: question for question in run['snapshot']['questions']}
    earned = {}
    for principal, item in run.get('survey_responses', {}).items():
        earned[principal] = sum(question.get('points', 1) for question_id, question in questions.items()
                                if _set_correct(question, item['answers'].get(question_id)))
    return sum(question.get('points', 1) for question in questions.values()), earned


def _set_correct(question, value):
    if value is None:
        return False
    return _answer_correct(question, value if isinstance(value, list) else [value])


def learning(state):
    """Per quiz, how many people answered both its warm-up and its post-test,
    and the share of those answers that were correct before and after."""
    result = []
    for activity in state.get('activities', []):
        runs = [run for run in state['runs'] if run['activity_id'] == activity['id'] and run['status'] != 'open']
        before = next((run for run in reversed(runs) if run.get('test') == 'warmup'), None)
        after = next((run for run in reversed(runs) if run.get('test') == 'post'), None)
        if not before or not after:
            continue
        common = {q['id']: q for q in before['snapshot']['questions']}
        questions = [(common[q['id']], q) for q in after['snapshot']['questions'] if q['id'] in common]
        people = set(before.get('survey_responses', {})) & set(after.get('survey_responses', {}))
        pairs = [(_set_correct(old, before['survey_responses'][p]['answers'].get(old['id'])),
                  _set_correct(new, after['survey_responses'][p]['answers'].get(new['id'])))
                 for p in people for old, new in questions
                 if old['id'] in before['survey_responses'][p]['answers'] and new['id'] in after['survey_responses'][p]['answers']]
        enough = len(people) >= SUPPRESS_BELOW and pairs
        result.append({'activity_id': activity['id'], 'title': activity['draft']['title'], 'matched': len(people),
                       'before': round(100 * sum(x for x, _ in pairs) / len(pairs)) if enough else None,
                       'after': round(100 * sum(y for _, y in pairs) / len(pairs)) if enough else None,
                       'suppressed_below': SUPPRESS_BELOW})
    return result
BOARD_ROWS = 5


def quiz_totals(state, now=None):
    """Points per participant from revealed quiz questions, by principal."""
    now = time.time() if now is None else now
    totals, available = {}, 0
    for run in state['runs']:
        snapshot = run['snapshot']
        if snapshot['kind'] != 'quiz' or 'participant' not in snapshot.get('audiences', ['participant']):
            continue
        deliveries = [*run.get('deliveries', []), *([run['delivery']] if run.get('delivery') else [])]
        responses = run.get('responses', {})
        for question in snapshot['questions']:
            ids = [item['id'] for item in deliveries if item.get('question_id') == question['id']]
            released = any(_delivery_status(item, now) == 'revealed' for item in deliveries
                           if item.get('question_id') == question['id'])
            points = question.get('points', 1)
            seen = set()
            for delivery_id in ids:
                for principal, response in responses.get(delivery_id, {}).items():
                    if principal.startswith('guest:') or principal in seen:
                        continue
                    seen.add(principal)
                    row = totals.setdefault(principal, {'earned': 0, 'available': 0})
                    if released:
                        selected = response['choice'] if isinstance(response['choice'], list) else [response['choice']]
                        row['earned'] += points if _answer_correct(question, selected) else 0
            available += points if released else 0
        if run.get('test'):
            points, earned = set_scores(run)
            available += points
            for principal, value in earned.items():
                if not principal.startswith('guest:'):
                    totals.setdefault(principal, {'earned': 0, 'available': 0})['earned'] += value
    for row in totals.values():
        row['available'] = available
    return totals


def standings(state, names):
    """Ranked rows. names maps a principal to the person's current name, or
    None when that place no longer has a person; those are left out."""
    rows = []
    for principal, total in quiz_totals(state).items():
        name = names(principal)
        if name:
            rows.append({'principal': principal, 'name': name, **total})
    rows.sort(key=lambda row: (-row['earned'], row['name'].casefold()))
    last = rank = None
    for index, row in enumerate(rows, 1):
        if row['earned'] != last:
            rank = index
        row['rank'], last = rank, row['earned']
    return rows


def masked(name):
    """First name and last initial, as the previous quiz shows on the hall."""
    parts = name.split()
    return 'Participant' if not parts else parts[0] + (f' {parts[-1][0]}.' if len(parts) > 1 else '')


def _participant_names(service, state):
    import event_config
    players = state.get('players', {})
    rows = {}

    def name(principal):
        place = players.get(principal)
        if not place:
            return None
        if place['pair'] not in rows:
            rows[place['pair']] = event_config.roster_row(service, place['pair'])
        row = rows[place['pair']]
        if not row or not 1 <= place['member'] <= len(row['members']):
            return None
        return row['members'][place['member'] - 1]['name'].strip() or None
    return name


def leaderboard_rows(service, state):
    """The full standings for staff: names as on the roster, and the team
    only when the event uses teams."""
    import event_people
    players = state.get('players', {})
    rows = standings(state, _participant_names(service, state))
    return [{'rank': row['rank'], 'name': row['name'], 'earned': row['earned'], 'available': row['available'],
             'label': event_people.label(service, players[row['principal']]['pair'], row['name'])}
            for row in rows]


def champion_blocked_reason(state, now=None):
    now = time.time() if now is None else now
    for run in state['runs']:
        if run['snapshot']['kind'] == 'quiz' and _autopilot_on(run) and run.get('delivery'):
            return 'Wait for the quiz to send its last question, or stop autopilot, before announcing the champion.'
        if run['snapshot']['kind'] != 'quiz' or run['status'] != 'open' or not run.get('delivery'):
            continue
        status = _delivery_status(run['delivery'], now)
        if status in {'open', 'paused'}:
            return 'Close open quiz questions before announcing the champion.'
        if status == 'closed':
            return 'Reveal or finish closed quiz questions before announcing the champion.'
    return None


def share_leaderboard(state, show, rows, *, prize=None, expected_revision):
    _revision(state, expected_revision)
    if show not in (*BOARD_KINDS, 'off'):
        raise ValueError('Choose standings, champion or off.')
    if prize is not None and (show != 'champion' or not isinstance(prize, str) or len(prize) > 200):
        raise ValueError('A prize line of up to 200 characters goes with the champion only.')
    if show == 'off':
        state['board'] = None
    else:
        if not any(row['earned'] > 0 for row in rows):
            raise Conflict('Reveal a scored quiz answer before showing the leaderboard.')
        if show == 'champion':
            reason = champion_blocked_reason(state)
            if reason:
                raise Conflict(reason)
        view = {'kind': show, 'rows': [{'rank': row['rank'], 'earned': row['earned'], 'name': masked(row['name'])}
                                       for row in rows[:BOARD_ROWS]]}
        if show == 'champion':
            view['tied'] = sum(row['rank'] == 1 for row in rows) > 1
            view['prize'] = (prize or '').strip()
        state['board'] = view
        for item in state['runs']:
            item['hall_shared'] = False
    state['revision'] += 1
    return deepcopy(state.get('board'))


# ── surveys and session ratings ────────────────────────────────────────
# A survey is self-paced: while its run is open, an attendee sees every
# question and sends all answers at once. A session rating is a survey linked
# to one agenda item. Answers are keyed by the signed-in person only to stop
# duplicates; staff see counts, averages and anonymous rows, never names.

SUPPRESS_BELOW = 5


def _distribution(question, values):
    """Counts per option, rating step or 0 to 10 score; None for text."""
    kind = question['type']
    if kind == 'text':
        return None
    size = 5 if kind == 'rating' else 11 if kind == 'nps' else len(question['options'])
    counts = [0] * size
    for value in values:
        for choice in (value if isinstance(value, list) else [value]):
            counts[choice - 1 if kind == 'rating' else choice] += 1
    return counts


def _summary(question, values):
    """Average for ratings and the net promoter score for 0 to 10 questions,
    shown only once enough people answered to keep them anonymous."""
    if len(values) < SUPPRESS_BELOW:
        return {}
    if question['type'] == 'rating':
        return {'average': round(sum(values) / len(values), 2)}
    if question['type'] == 'nps':
        promoters = sum(1 for value in values if value >= 9)
        detractors = sum(1 for value in values if value <= 6)
        return {'average': round(sum(values) / len(values), 2),
                'nps': round(100 * (promoters - detractors) / len(values))}
    if question['type'] == 'text':
        return {'text_answers': len(values)}
    return {}


def _survey_analytics(run):
    responses = list(run.get('survey_responses', {}).values())
    analytics = []
    for question in run['snapshot']['questions']:
        values = [item['answers'][question['id']] for item in responses if question['id'] in item['answers']]
        enough = len(values) >= SUPPRESS_BELOW
        analytics.append({'question_id': question['id'], 'respondents': len(values), 'denominator': len(responses),
                          'distribution': _distribution(question, values) if enough else None,
                          'correct_count': None, 'median_seconds': None, 'viewed': None,
                          'suppressed_below': SUPPRESS_BELOW, **_summary(question, values)})
    return analytics


def submit_survey_guard(run):
    if self_paced(run):
        raise Conflict('Send all survey answers together.')


def submit_survey(state, run_id, principal, answers):
    """Record one person's answers to an open survey. An identical retry
    returns the first receipt; different answers are refused."""
    if not isinstance(principal, str) or not principal:
        raise PermissionError('An individual session is required.')
    run = _find_run(state, run_id)
    if not self_paced(run):
        raise Conflict('Answer this activity one question at a time.')
    questions = {question['id']: question for question in run['snapshot']['questions']}
    if not isinstance(answers, dict) or set(answers) - set(questions):
        raise ValueError('Answer the questions in this survey.')
    clean = {}
    for question_id, value in answers.items():
        if value is None or (isinstance(value, str) and not value.strip()) or value == []:
            continue
        clean[question_id] = _choice(questions[question_id], value)
    missing = [q['prompt'] for q in run['snapshot']['questions'] if q.get('required') and q['id'] not in clean]
    if missing:
        raise ValueError('Answer the required question: ' + missing[0])
    if not clean:
        raise ValueError('Answer at least one question before sending.')
    previous = run.get('survey_responses', {}).get(principal)
    if previous:
        if previous['answers'] != clean:
            raise Conflict('You have already sent this survey.')
        return deepcopy(previous['receipt'])
    if not survey_open(run):
        raise Conflict('This survey has closed.')
    receipt = {'id': uuid4().hex, 'run_id': run_id, 'received_at': time.time()}
    run.setdefault('survey_responses', {})[principal] = {'answers': clean, 'receipt': receipt}
    return deepcopy(receipt)


def survey_open(run, now=None):
    """An open survey run whose optional closing time has not passed."""
    return run['status'] == 'open' and (run.get('closes_at') is None or (time.time() if now is None else now) < run['closes_at'])


def survey_view(run, principal=None):
    """An open survey as an attendee sees it, with their own answers if sent."""
    snapshot = run['snapshot']
    view = {'id': run['id'], 'activity_id': run['activity_id'], 'title': snapshot['title'],
            'description': snapshot.get('description', ''), 'kind': 'survey', 'status': run['status'],
            'questions': [{key: question[key] for key in ('id', 'type', 'prompt', 'options', 'required') if key in question}
                          for question in snapshot['questions']]}
    if run.get('closes_at') is not None:
        view['closes_at'] = run['closes_at']
    if snapshot.get('agenda_item_id'):
        view['agenda_item_id'] = snapshot['agenda_item_id']
    if run.get('test'):
        view['test'] = run['test']
    own = run.get('survey_responses', {}).get(principal) if principal else None
    view['submitted'] = bool(own)
    if own:
        view['answers'] = deepcopy(own['answers'])
    return view


def session_ratings(state):
    """Average rating per agenda session, across that session's rating runs."""
    sessions = {}
    for run in state.get('runs', []):
        snapshot = run['snapshot']
        if snapshot['kind'] != 'survey' or not snapshot.get('agenda_item_id'):
            continue
        rating = next((q for q in snapshot['questions'] if q['type'] == 'rating'), None)
        if not rating:
            continue
        values = [item['answers'][rating['id']] for item in run.get('survey_responses', {}).values()
                  if rating['id'] in item['answers']]
        entry = sessions.setdefault(snapshot['agenda_item_id'], {'agenda_item_id': snapshot['agenda_item_id'],
                                                                 'title': snapshot['title'], 'values': []})
        entry['values'].extend(values)
    result = []
    for entry in sessions.values():
        values = entry.pop('values')
        entry['respondents'] = len(values)
        entry['suppressed_below'] = SUPPRESS_BELOW
        entry['average'] = round(sum(values) / len(values), 2) if len(values) >= SUPPRESS_BELOW else None
        result.append(entry)
    return result


def open_session_rating(state, item, audiences, *, expected_revision, minutes=None):
    """Publish (or reuse) the standard rating survey for one agenda session and open it."""
    _revision(state, expected_revision)
    if audiences is None:
        audiences = ['participant', 'guest']
    if (not isinstance(audiences, list) or not audiences or len(set(audiences)) != len(audiences)
            or any(audience not in ('participant', 'guest') for audience in audiences)):
        raise ValueError('Choose the allowed audiences for this activity.')
    if any(run['status'] == 'open' and run['snapshot'].get('agenda_item_id') == item['id'] for run in state['runs']):
        raise Conflict('The rating for this session is already open.')
    activity = next((entry for entry in state['activities'] if not entry.get('archived')
                     and entry['draft'].get('agenda_item_id') == item['id'] and entry['draft']['kind'] == 'survey'), None)
    title = _text('Rate: ' + (item.get('title') or 'this session'), 120, 'an activity title')
    if activity is None:
        draft = save_draft(state, {'title': title, 'kind': 'survey', 'agenda_item_id': item['id'], 'audiences': audiences,
                                   'questions': [dict(question) for question in SESSION_RATING_QUESTIONS]},
                           expected_revision=state['revision'])
        activity = _activity(state, draft['id'])
    elif activity['draft'].get('audiences') != audiences:
        save_draft(state, {'id': activity['id'], 'title': activity['draft']['title'], 'kind': 'survey',
                           'agenda_item_id': item['id'], 'audiences': audiences,
                           'description': activity['draft'].get('description', ''),
                           'questions': deepcopy(activity['draft']['questions'])}, expected_revision=state['revision'])
    latest = activity['versions'][-1] if activity['versions'] else None
    if latest is None or latest['snapshot'] != activity['draft']:
        latest = publish(state, activity['id'], expected_revision=state['revision'])
    return open_run(state, activity['id'], latest['version'], expected_revision=state['revision'], minutes=minutes)


def _answer_correct(question, selected):
    """Whether a list of selected options scores. A resolved prediction can
    have several winning options when they tie; any one of them scores."""
    correct = question.get('correct') or []
    if question.get('any_correct'):
        return len(selected) == 1 and selected[0] in correct
    return bool(correct) and selected == correct


# ── predictions ────────────────────────────────────────────────────────
# As in the previous quiz: participants predict the Final winner (finalist
# teams cannot) before the Final pitches, or the scenario whose teams score
# best in the preliminary rounds. The answer is unknown when it opens; the
# organizer resolves it from the published results, and then it scores.
PREDICTIONS = {
    'final': ('Predict the Final winner', 'Which finalist team will win the Final?'),
    'scenario': ('Predict the top scenario', 'Teams on which scenario will score highest in the preliminary rounds?'),
}


def prediction_options(service, about):
    if about == 'final':
        final = service.final_event.get(service)
        if final.get('status') != 'ready' or len(final.get('pairs', [])) < 2:
            raise Conflict('Open the winner prediction after announcing the finalists and before pitching begins.')
        return {'options': ['Team %d' % pair for pair in final['pairs']][:8], 'pairs': final['pairs'][:8],
                'final_run': final.get('run_id')}
    if about == 'scenario':
        scenarios = [item for item in (getattr(service, 'CONTENT', None) or {}).get('scenarios', []) if item.get('id')][:8]
        if len(scenarios) < 2:
            raise Conflict('Add at least two scenarios before predicting the top one.')
        return {'options': [_text(item.get('name') or item['id'], 150, 'a scenario name') for item in scenarios],
                'scenarios': [item['id'] for item in scenarios]}
    raise ValueError('Choose a Final winner or top scenario prediction.')


def open_prediction(state, about, choices, *, points=2, audiences=None, expected_revision):
    _revision(state, expected_revision)
    if type(points) is not int or not 1 <= points <= 100:
        raise ValueError('Choose 1 to 100 points for a correct prediction.')
    if any(run['status'] == 'open' and (run['snapshot'].get('prediction') or {}).get('about') == about
           and (run.get('delivery') or {}).get('status') != 'revealed' for run in state['runs']):
        raise Conflict('This prediction is already open.')
    audiences = audiences or ['participant']
    if (not isinstance(audiences, list) or len(set(audiences)) != len(audiences)
            or any(audience not in ('participant', 'guest') for audience in audiences)):
        raise ValueError('Choose the allowed audiences for this activity.')
    title, prompt = PREDICTIONS[about]
    prediction = {'about': about, **{key: value for key, value in choices.items() if key != 'options'}}
    if about == 'final':
        prediction['excluded'] = list(choices['pairs'])
    draft = {'id': uuid4().hex, 'title': title, 'kind': 'quiz', 'description': '', 'audiences': audiences,
             'questions': [{'id': uuid4().hex, 'type': 'single', 'prompt': prompt, 'options': list(choices['options']),
                            'correct': [], 'points': points}],
             'prediction': prediction}
    state['activities'].append({'id': draft['id'], 'draft': draft, 'versions': []})
    state['revision'] += 1
    publish(state, draft['id'], expected_revision=state['revision'])
    run = open_run(state, draft['id'], 1, expected_revision=state['revision'])
    return open_question(state, run['id'], run['snapshot']['questions'][0]['id'],
                         expected_revision=state['revision'], duration=None)


def prediction_keys(service, run):
    """The winning option indexes, from the published results."""
    prediction = run['snapshot'].get('prediction') or {}
    if prediction.get('about') == 'final':
        final = service.final_event.get(service)
        if final.get('status') != 'completed':
            raise Conflict('Publish the confirmed Final winners first.')
        if prediction.get('final_run') != final.get('run_id'):
            raise Conflict('The Final lineup changed. Finish this prediction without scoring it.')
        winner = next((row.get('pair') for row in final.get('published_rows', []) if row.get('rank') == 1), None)
        if winner not in prediction['pairs']:
            raise Conflict('The published Final has no winner for this prediction. Check the Final results.')
        return [prediction['pairs'].index(winner)]
    if prediction.get('about') == 'scenario':
        if service.kv_get('reveal', 'hidden') not in {'scores', 'top3', 'winners'} and service.public_mode() != 'live':
            raise Conflict('Release preliminary results before resolving the scenario prediction.')
        totals = {}
        for row in service.leaderboard():
            totals.setdefault(row['scenario'], []).append(row['total'])
        means = {key: Fraction(sum(values), len(values)) for key, values in totals.items() if values}
        if not means:
            raise Conflict('Preliminary results are unavailable.')
        best = max(means.values())
        return [index for index, scenario in enumerate(prediction['scenarios']) if means.get(scenario) == best]
    raise Conflict('Choose a prediction.')


def resolve_prediction(state, run_id, keys, *, expected_revision):
    _revision(state, expected_revision)
    run = _run(state, run_id)
    if not run['snapshot'].get('prediction'):
        raise Conflict('Choose a prediction.')
    _settle(run)
    delivery = run.get('delivery') or {}
    if delivery.get('status') != 'closed':
        raise Conflict('Close the prediction before resolving it.')
    question = run['snapshot']['questions'][0]
    if not keys:
        raise Conflict('None of the options won, so this prediction cannot be scored. Finish it instead.')
    question.update(correct=sorted(keys), any_correct=True)
    delivery['status'] = 'revealed'
    delivery['revealed_at'] = time.time()
    state['revision'] += 1
    return deepcopy(run)


# ── People's Choice ────────────────────────────────────────────────────
# As in the previous quiz: once the finalists have pitched, attendees vote for
# one finalist team; members of the finalist teams do not vote. It is an
# unscored poll, so its result is shown only when the organizer reveals it.
PEOPLES_CHOICE_PROMPT = 'Which finalist team gets your vote for People’s Choice?'


def finalists_for_vote(service):
    """The Final's teams, once their pitches are over, as vote options."""
    final = service.final_event.get(service)
    if final.get('status') not in {'review', 'completed'} or len(final.get('pairs', [])) < 2:
        raise Conflict('Open People’s Choice after the finalist pitches.')
    return [{'pair': pair, 'label': 'Team %d' % pair} for pair in final['pairs']][:8]


def open_peoples_choice(state, finalists, audiences, *, expected_revision):
    _revision(state, expected_revision)
    if any(run['status'] == 'open' and run['snapshot'].get('peoples_choice') for run in state['runs']):
        raise Conflict('People’s Choice is already open.')
    draft = save_draft(state, {'title': 'People’s Choice', 'kind': 'poll',
                               'audiences': audiences or ['participant'],
                               'questions': [{'type': 'single', 'prompt': PEOPLES_CHOICE_PROMPT,
                                              'options': [item['label'] for item in finalists]}]},
                       expected_revision=state['revision'])
    activity = _activity(state, draft['id'])
    activity['draft']['peoples_choice'] = {'pairs': [item['pair'] for item in finalists]}
    publish(state, draft['id'], expected_revision=state['revision'])
    run = open_run(state, draft['id'], 1, expected_revision=state['revision'])
    return open_question(state, run['id'], run['snapshot']['questions'][0]['id'],
                         expected_revision=state['revision'], duration=None)


def voting_excluded(run, identity):
    """Whether this attendee is on a finalist team of this People's Choice."""
    pairs = ((run['snapshot'].get('peoples_choice') or {}).get('pairs')
             or (run['snapshot'].get('prediction') or {}).get('excluded') or [])
    return bool(pairs) and identity.get('role') == 'participant' and identity.get('pair') in pairs


def survey_csv(state, workspace, run_id):
    """One anonymous row per survey response, in a random-free stable order."""
    def safe(value):
        text = str(value)
        return "'" + text if text.lstrip().startswith(('=','+','-','@')) or text.startswith(('\t','\r','\n')) else text
    run = next((item for item in state.get('runs', []) if item['id'] == run_id), None)
    if not run or run['snapshot']['kind'] != 'survey':
        raise Conflict('Choose a survey run.')
    questions = run['snapshot']['questions']
    buffer = io.StringIO(newline='')
    writer = csv.writer(buffer)
    writer.writerow(['workspace', 'survey', 'response', 'received_utc', *[safe(q['prompt']) for q in questions]])
    rows = sorted(run.get('survey_responses', {}).values(), key=lambda item: item['receipt']['received_at'])
    for number, item in enumerate(rows, 1):
        cells = []
        for question in questions:
            value = item['answers'].get(question['id'])
            if value is None:
                cells.append('')
            elif question['type'] in {'single', 'multi', 'true_false'}:
                cells.append(safe('; '.join(question['options'][i] for i in (value if isinstance(value, list) else [value]))))
            else:
                cells.append(safe(value))
        received = datetime.fromtimestamp(item['receipt']['received_at'], timezone.utc).isoformat(timespec='minutes')
        writer.writerow([safe(workspace), safe(run['snapshot']['title']), number, received, *cells])
    return ('\ufeff' + buffer.getvalue()).encode('utf-8')


def desk_view(state):
    """Project aggregate results without returning individual responses."""
    result = deepcopy({key:value for key,value in state.items() if key not in {'runs','qa','qa_request_aliases','quiz_enabled','players'}})
    result['runs'] = [deepcopy({key:value for key,value in run.items() if key not in {'responses', 'survey_responses'}})
                      for run in state.get('runs', [])]
    for run in result['runs']:
        _settle(run)
    result['qa'] = [{**{key:item[key] for key in ('id','text','status','answer','created_at','audience','merged_into') if key in item},
                     'votes':len(item.get('votes', []))}
                    for item in state.get('qa', [])]
    for source, run in zip(state.get('runs', []), result['runs']):
        responses = source.get('responses', {})
        delivery = run.get('delivery') or {}
        deliveries = [*run.get('deliveries', []), *([delivery] if delivery else [])]
        question_analytics = []
        for question in run['snapshot']['questions']:
            attempts = [item for item in deliveries if item.get('question_id') == question['id']]
            if not attempts:
                continue
            people = {}
            for attempt in attempts:
                for principal, response in responses.get(attempt['id'], {}).items():
                    people.setdefault(principal, (response, attempt))
            total = len(people)
            distribution = correct_count = median_seconds = None
            if total >= 5:
                distribution = _distribution(question, [response['choice'] for response, _ in people.values()])
                elapsed = [response.get('elapsed_seconds', max(0, response['receipt']['received_at'] - attempt['opened_at']))
                           for response, attempt in people.values()]
                median_seconds = round(statistics.median(elapsed), 1)
                if run['snapshot']['kind'] == 'quiz' and any(item['status'] == 'revealed' for item in attempts):
                    correct_count = sum(_answer_correct(question, response['choice'] if isinstance(response['choice'], list) else [response['choice']])
                                        for response, _ in people.values())
            question_analytics.append({'question_id':question['id'], 'respondents':total, 'denominator':total,
                'distribution':distribution, 'correct_count':correct_count, 'median_seconds':median_seconds,
                'viewed':None, 'suppressed_below':5, **_summary(question, [response['choice'] for response, _ in people.values()])})
        if self_paced(source):
            question_analytics = _survey_analytics(source)
            run['respondents'] = len(source.get('survey_responses', {}))
        run['question_analytics'] = question_analytics
        run['analytics'] = next((item for item in question_analytics if item['question_id'] == run.get('active_question_id')),
            {'respondents':0, 'denominator':0, 'distribution':None, 'correct_count':None, 'median_seconds':None,
             'viewed':None, 'suppressed_below':5})
    result['now'] = time.time()
    result['session_ratings'] = session_ratings(state)
    result['learning'] = learning(state)
    return result


def operator_view(state):
    """Published activities and operational counts, without drafts or private data."""
    def snapshot(source):
        return {**{k:deepcopy(source[k]) for k in ('id','title','kind','description','audiences','plan') if k in source},
                'questions':[{k:deepcopy(q[k]) for k in ('id','type','prompt','options','points','seconds') if k in q}
                             for q in source.get('questions', [])]}

    activities = [{'id':item['id'], 'versions':[{'version':v['version'], 'snapshot':snapshot(v['snapshot'])}
                                               for v in item.get('versions', [])]}
                  for item in state.get('activities', []) if item.get('versions')]
    runs = []
    for source in state.get('runs', []):
        run = deepcopy({k:source[k] for k in ('id','activity_id','version','status','delivery',
                                               'deliveries','active_question_id','hall_shared','autopilot','delivered_question_ids') if k in source})
        run['snapshot'] = snapshot(source['snapshot'])
        _settle(run)
        delivery = run.get('delivery') or {}
        attempts = [item for item in [*run.get('deliveries', []), delivery]
                    if item.get('question_id') == run.get('active_question_id')]
        respondents = {principal for attempt in attempts
                       for principal in source.get('responses', {}).get(attempt.get('id'), {})}
        run['respondents'] = len(respondents)
        runs.append(run)
    return {'revision':state['revision'], 'now':time.time(),
            'activities':activities, 'runs':runs, 'board':deepcopy(state.get('board'))}


def hall_view(state):
    """Return only explicitly shared, currently released information."""
    run = next((item for item in state['runs'] if item.get('hall_shared') and item.get('status') == 'open'), None)
    if (not run or not run.get('delivery')) and state.get('board'):
        return deepcopy(state['board'])
    if not run or not run.get('delivery'):
        return None
    player = player_view(run)
    if not player['questions']:
        return None
    question = player['questions'][0]
    view = {'title': player['title'], 'kind': player['kind'], 'prompt': question['prompt'],
            'status': player['delivery']['status'], 'ends_at': player['delivery']['ends_at'],
            'opened_at': player['delivery']['opened_at'], 'progress': player['progress']}
    if _autopilot_on(run) and run['autopilot']['status'] == 'running':
        view['next_at'] = run['autopilot']['queue'][0]['opens_at']
    if question['type'] in {'single', 'multi', 'true_false'}:
        # The same choices attendees see on their phones; what is correct stays hidden.
        view['options'] = question['options']
    if player['delivery']['status'] == 'revealed':
        if question.get('correct'):
            view['correct'] = question['correct']
        if question.get('explanation'):
            view['explanation'] = question['explanation']
        stats = next(item for item in desk_view(state)['runs'] if item['id'] == run['id'])['analytics']
        if stats['distribution'] is not None:
            view['distribution'] = stats['distribution']
            view['respondents'] = stats['respondents']
            view['options'] = (['1', '2', '3', '4', '5'] if question['type'] == 'rating'
                               else NPS_LABELS if question['type'] == 'nps' else question['options'])
    return view


def hall_quiz(service):
    """Adapt the privacy-filtered hall projection to the existing room renderer."""
    if os.environ.get('EVENTMARSHAL_ENGAGEMENT_V2') != '1':
        return None
    view = hall_view(_read(service.DB, KEY, empty()))
    if view and view['kind'] in BOARD_KINDS:
        return view if _module_on(service, 'quiz') else None
    if not view or not _module_on(service, view['kind']):
        return None
    options = [{'key': chr(ord('A') + index), 'text': text} for index, text in enumerate(view.get('options', []))]
    result = {'kind': 'question', 'prompt': view['prompt'], 'status': view['status'],
              'start': view['opened_at'], 'end': view['ends_at'], 'options': options,
              'activity': view['kind'], 'progress': view['progress'], 'next': view.get('next_at'),
              'results_pending': view['status'] == 'closed'}
    if 'explanation' in view:
        result['explanation'] = view['explanation']
    if 'correct' in view:
        result['correct'] = [options[index]['key'] for index in view['correct']]
    if 'distribution' in view:
        result['bars'] = [{**option, 'count': view['distribution'][index]} for index, option in enumerate(options)]
    return result


def _apply(state, action, payload, expected_revision, db=None):
    _tick(state)
    if action in {'skip_question', 'close_question', 'pause_question', 'extend_question'}:
        _same_step(state, payload)
    if action == 'start_autopilot':
        return start_autopilot(state, payload.get('run_id'), expected_revision=expected_revision,
                               at=payload.get('at'), hall=payload.get('hall', False))
    if action == 'skip_question':
        return skip_question(state, payload.get('run_id'), expected_revision=expected_revision)
    if action == 'stop_autopilot':
        return stop_autopilot(state, payload.get('run_id'), expected_revision=expected_revision)
    if action == 'save':
        return save_draft(state, payload, expected_revision=expected_revision)
    if action == 'publish':
        return publish(state, payload.get('activity_id'), expected_revision=expected_revision)
    if action == 'archive_draft':
        return archive_draft(state, payload.get('activity_id'), payload.get('archive'), expected_revision=expected_revision)
    if action == 'open_run':
        return open_run(state, payload.get('activity_id'), payload.get('version'), expected_revision=expected_revision,
                        minutes=payload.get('minutes'), test=payload.get('test'))
    if action == 'copy_quiz_bank':
        return copy_quiz_bank(state, db, expected_revision=expected_revision)
    if action == 'finish_run':
        return finish_run(state, payload.get('run_id'), expected_revision=expected_revision)
    if action == 'open_question':
        return open_question(state, payload.get('run_id'), payload.get('question_id'), expected_revision=expected_revision,
                             duration=payload.get('duration', 15), auto_reveal=payload.get('auto_reveal', False))
    if action == 'close_question':
        return close_question(state, payload.get('run_id'), expected_revision=expected_revision)
    if action == 'pause_question':
        return pause_question(state, payload.get('run_id'), expected_revision=expected_revision)
    if action == 'resume_question':
        return resume_question(state, payload.get('run_id'), expected_revision=expected_revision)
    if action == 'extend_question':
        return extend_question(state, payload.get('run_id'), payload.get('seconds'), expected_revision=expected_revision)
    if action == 'resend_question':
        return resend_question(state, payload.get('run_id'), expected_revision=expected_revision, duration=payload.get('duration', 15),
                               auto_reveal=payload.get('auto_reveal', False))
    if action == 'open_prediction':
        return open_prediction(state, payload['about'], payload['choices'], points=payload.get('points', 2),
                               audiences=payload.get('audiences'), expected_revision=expected_revision)
    if action == 'resolve_prediction':
        return resolve_prediction(state, payload.get('run_id'), payload['keys'], expected_revision=expected_revision)
    if action == 'open_peoples_choice':
        return open_peoples_choice(state, payload['finalists'], payload.get('audiences'), expected_revision=expected_revision)
    if action == 'share_leaderboard':
        return share_leaderboard(state, payload.get('show'), payload.get('rows', []), prize=payload.get('prize'),
                                 expected_revision=expected_revision)
    if action == 'share_hall':
        return share_hall(state, payload.get('run_id'), payload.get('share'), expected_revision=expected_revision)
    if action == 'configure_questions':
        return configure_questions(state, participants=payload.get('participants'), guests=payload.get('guests'), expected_revision=expected_revision)
    if action == 'moderate_question':
        return moderate_question(state, payload.get('id'), payload.get('decision'), answer=payload.get('answer'), expected_revision=expected_revision)
    if action == 'merge_question':
        return merge_question(state, payload.get('id'), payload.get('target_id'), expected_revision=expected_revision)
    if action == 'copy_legacy_pack':
        return copy_legacy_pack(state, db, payload, expected_revision=expected_revision)
    if action == 'open_session_rating':
        return open_session_rating(state, payload['agenda_item'], payload.get('audiences'), expected_revision=expected_revision,
                                   minutes=payload.get('minutes'))
    return reveal_question(state, payload.get('run_id'), expected_revision=expected_revision)


def _read(db, key, default):
    row = db.execute('SELECT v FROM kv WHERE k=?', (key,)).fetchone()
    value = json.loads(row['v']) if row else default
    return _tick(value) if key == KEY else value


def _write(db, key, value):
    db.execute('INSERT INTO kv(k,v) VALUES(?,?) ON CONFLICT(k) DO UPDATE SET v=excluded.v',
               (key, json.dumps(value)))


# The catalog is one JSON value that grows with every answer. Parsing it again
# for each answer and each attendee poll is what made both slower as an event
# went on. The last parsed copy is kept with the exact text it came from and is
# reused only while the stored text is unchanged, so another process's write,
# a workspace switch or a rollback is always picked up. The shared copy is
# read and changed only under service.LOCK, and nothing may keep it after
# the lock is released.
_PARSED = {'raw': None, 'state': None}


def _read_shared(db):
    row = db.execute('SELECT v FROM kv WHERE k=?', (KEY,)).fetchone()
    if not row:
        return empty()
    raw = row['v']
    if _PARSED['raw'] != raw:
        _PARSED.update(raw=None, state=json.loads(raw))
        _PARSED['raw'] = raw
    return _tick(_PARSED['state'])


def _write_shared(db, state):
    raw = json.dumps(state)
    db.execute('INSERT INTO kv(k,v) VALUES(?,?) ON CONFLICT(k) DO UPDATE SET v=excluded.v', (KEY, raw))
    return raw


def _forget_shared():
    _PARSED.update(raw=None, state=None)


def _validate_command(action, payload):
    if not isinstance(action, str) or action not in PAYLOAD_FIELDS or not isinstance(payload, dict):
        raise ValueError('Choose a supported catalog operation.')
    allowed, required = PAYLOAD_FIELDS[action]
    if set(payload) - allowed or required - set(payload):
        raise ValueError('Use the supported fields for this operation.')


def _legacy_delivery_open(db, *, include_audience=True):
    now = time.time()
    try:
        quiz = _read(db, 'event_quiz_v1', {})
        audience = _read(db, 'audience_questions_v1', {}) if include_audience else {}
        if not isinstance(quiz, dict) or not isinstance(audience, dict):
            raise ValueError
        runs, packs = quiz.get('runs', []), audience.get('packs', [])
        if not isinstance(runs, list) or not isinstance(packs, list):
            raise ValueError
        for item, active_status, deadline_key, clock in [
                *((item, 'open', 'end', now) for item in runs),
                *((item, 'live', 'closesAt', now * 1000) for item in packs)]:
            if not isinstance(item, dict) or not isinstance(item.get('status'), str):
                raise ValueError
            if item['status'] != active_status:
                continue
            deadline = item.get(deadline_key)
            if deadline is not None and (type(deadline) not in (int, float) or not math.isfinite(deadline)):
                raise ValueError
            if deadline is None or deadline > clock:
                return True
        return False
    except (ValueError, TypeError, OverflowError) as error:
        raise Conflict('Legacy delivery state requires inspection before sending a question.') from error


def legacy_preview(db):
    """Inventory historical data without interpreting or changing scores."""
    quiz = _read(db, 'event_quiz_v1', {})
    audience = _read(db, 'audience_questions_v1', {})
    archive = _read(db, 'event_quiz_reset_archive_v1', [])
    if not isinstance(quiz, dict) or not isinstance(audience, dict) or not isinstance(archive, list):
        raise ValueError('Legacy records require inspection before inventory.')
    answers = quiz.get('answers', {})
    runs = quiz.get('runs', [])
    if not isinstance(answers, dict) or not isinstance(runs, list) or any(not isinstance(run, dict) for run in runs):
        raise ValueError('Legacy quiz records require inspection before inventory.')
    if any(not isinstance(entries, dict) for entries in answers.values()):
        raise ValueError('Legacy quiz answer records require inspection before inventory.')
    archive_runs = archive_answers = 0
    for entry in archive:
        if not isinstance(entry, dict) or not isinstance(entry.get('state'), dict):
            raise ValueError('Legacy quiz reset archives require inspection before inventory.')
        previous = entry['state']
        previous_runs, previous_answers = previous.get('runs'), previous.get('answers')
        if (not isinstance(previous_runs, list) or any(not isinstance(run, dict) for run in previous_runs)
                or not isinstance(previous_answers, dict)
                or any(not isinstance(items, dict) for items in previous_answers.values())):
            raise ValueError('Legacy quiz reset archives require inspection before inventory.')
        archive_runs += len(previous_runs)
        archive_answers += sum(len(items) for items in previous_answers.values())
    cases = {'voided':sum(run.get('status') == 'void' for run in runs),
             'unscored':sum(run.get('points') == 0 for run in runs),
             'excluded_audiences':sum(bool(run.get('excluded')) for run in runs),
             'predictions':sum(bool(run.get('prediction')) for run in runs),
             'warmup_or_post':sum(run.get('kind') in {'warmup', 'post'} for run in runs),
             'catchup_or_waiting':sum(run.get('kind') == 'waiting' or bool(run.get('catchup')) for run in runs),
             'open':sum(run.get('status') == 'open' for run in runs)}
    packs = audience.get('packs', [])
    if not isinstance(packs, list) or any(not isinstance(item, dict) for item in packs):
        raise ValueError('Legacy audience records require inspection before inventory.')
    if any(item.get('status') == 'draft' and (not isinstance(item.get('id'), str) or
           not isinstance(item.get('questions', []), list)) for item in packs):
        raise ValueError('Legacy audience drafts require inspection before inventory.')
    drafts = [{'id':item['id'], 'title':item.get('title',''), 'question_count':len(item.get('questions', [])),
               'digest':_legacy_digest(item)} for item in packs if item.get('status') == 'draft']
    records = db.execute('SELECT count(*) AS n FROM kv WHERE k LIKE ?', ('audience_answers_v1:%',)).fetchone()['n']
    return {'quiz':{'revision':quiz.get('rev', 0), 'runs':len(runs),
                    'answering_accounts':len(answers), 'answer_entries':sum(len(entries) for entries in answers.values()),
                    'archives':len(archive), 'archive_runs':archive_runs,
                    'archive_answer_entries':archive_answers, 'cases':cases},
            'audience':{'revision':audience.get('rev', 0), 'packs':len(packs),
                        'draft_packs':sum(item.get('status') == 'draft' for item in packs),
                        'answer_records':records, 'drafts':drafts},
            'historical_results':'retained_in_legacy', 'changes_made':False}


def _legacy_digest(pack):
    return hashlib.sha256(json.dumps(pack, sort_keys=True, separators=(',', ':'), ensure_ascii=True).encode()).hexdigest()


def copy_legacy_pack(state, db, payload, *, expected_revision):
    """Copy one frozen legacy draft; never mutate old packs or historical results."""
    _revision(state, expected_revision)
    pack_id, digest = payload.get('pack_id'), payload.get('source_digest')
    if not isinstance(pack_id, str) or not re.fullmatch(r'[0-9a-f]{32}', pack_id) or not isinstance(digest, str) or not re.fullmatch(r'[0-9a-f]{64}', digest):
        raise ValueError('Choose a valid legacy draft and preview.')
    if os.environ.get('EVENTMARSHAL_ENGAGEMENT_V2') != '1':
        raise Conflict('Enable the new runner before copying a legacy draft.')
    if pack_id in state.get('legacy_imports', {}):
        raise Conflict('This legacy draft was already copied.')
    source = _read(db, 'audience_questions_v1', {})
    pack = next((item for item in source.get('packs', []) if item.get('id') == pack_id), None)
    if not pack or pack.get('status') != 'draft' or _legacy_digest(pack) != digest:
        raise Conflict('The legacy draft changed. Review the inventory again.')
    questions = pack.get('questions')
    if not isinstance(questions, list) or not questions or any(
            not isinstance(question, dict) or not isinstance(question.get('id'), str) or
            not re.fullmatch(r'[0-9a-f]{32}', question['id']) for question in questions):
        raise ValueError('This legacy draft has invalid question identifiers.')
    if len({question['id'] for question in questions}) != len(questions):
        raise ValueError('This legacy draft has duplicate question identifiers.')
    converted = []
    for question in questions:
        kind = question.get('type')
        if kind == 'choice':
            options = question.get('options')
            if not isinstance(options, list) or any(not isinstance(option, dict) for option in options):
                raise ValueError('This legacy draft has invalid answer options.')
            converted.append({'type':'single', 'prompt':question.get('prompt'),
                              'options':[option.get('text') for option in options]})
        elif kind in {'rating','text'}:
            converted.append({'type':kind, 'prompt':question.get('prompt')})
        else:
            raise ValueError('This legacy draft contains an unsupported question type.')
    draft = save_draft(state, {'title':pack.get('title'), 'description':pack.get('description',''),
                               'kind':'poll', 'questions':converted}, expected_revision=expected_revision)
    state.setdefault('legacy_imports', {})[pack_id] = {'activity_id':draft['id'], 'source_digest':digest,
        'question_map':{old['id']:new['id'] for old, new in zip(pack['questions'], draft['questions'])}}
    return draft


def copy_quiz_bank(state, db, *, expected_revision):
    """Copy the old quiz's questions, with the organizer's edits, into two hub
    drafts: a quiz for questions with a correct answer and a poll for the rest.
    The old quiz, its answers and its scores are not changed."""
    import event_quiz
    _revision(state, expected_revision)
    if 'quiz_bank' in state.get('legacy_imports', {}):
        raise Conflict('The quiz questions were already copied.')
    legacy = _read(db, event_quiz.KEY, None) or {'edits': {}}
    scored, unscored = [], []
    for item in event_quiz.current_bank({'edits': legacy.get('edits') or {}}):
        options = [option.get('text') for option in item.get('options') or []]
        if item.get('type') not in ('mc', 'tf') or not 2 <= len(options) <= 8:
            continue
        keys = [option.get('key') for option in item['options']]
        question = {'type': 'single', 'prompt': item.get('prompt'), 'options': options}
        if item.get('correct') in keys:
            question.update(correct=[keys.index(item['correct'])], points=max(1, min(100, int(item.get('points') or 1))))
            if item.get('explanation'):
                question['explanation'] = item['explanation']
            scored.append(question)
        else:
            unscored.append(question)
    if not scored and not unscored:
        raise Conflict('There are no quiz questions to copy.')
    created = []
    for kind, questions, title in (('quiz', scored, 'Copied quiz questions'), ('poll', unscored, 'Copied quiz polls')):
        for start in range(0, len(questions), 100):
            part = '' if len(questions) <= 100 else ' (%d)' % (start // 100 + 1)
            created.append(save_draft(state, {'title': title + part, 'kind': kind, 'audiences': ['participant'],
                                              'questions': questions[start:start + 100]},
                                      expected_revision=state['revision']))
    state.setdefault('legacy_imports', {})['quiz_bank'] = {'activity_ids': [draft['id'] for draft in created]}
    return {'drafts': [{'id': draft['id'], 'kind': draft['kind'], 'questions': len(draft['questions'])} for draft in created]}


def analytics_csv(state, workspace, run_id=None):
    """Export aggregate response metrics; never include individual responses."""
    def safe(value):
        text = str(value)
        return "'" + text if text.lstrip().startswith(('=','+','-','@')) or text.startswith(('\t','\r','\n')) else text
    projected = desk_view(state)
    runs = [run for run in projected['runs'] if run_id is None or run['id'] == run_id]
    if run_id is not None and not runs:
        raise Conflict('The requested run does not exist.')
    if sum(len(run['question_analytics']) for run in runs) > 10000:
        raise ValueError('Export one run at a time for this event.')
    buffer = io.StringIO(newline='')
    writer = csv.writer(buffer)
    writer.writerow(['generated_utc','workspace','activity','version','run_id','question','points_per_correct_answer','respondents',
                     'denominator','views','option_counts','correct_count','median_seconds','suppressed_below'])
    generated = datetime.now(timezone.utc).isoformat(timespec='seconds')
    for run in runs:
        questions = {item['id']:item for item in run['snapshot']['questions']}
        for metric in run['question_analytics']:
            question = questions[metric['question_id']]
            labels = ['1','2','3','4','5'] if question['type'] == 'rating' else NPS_LABELS if question['type'] == 'nps' else question['options']
            counts = metric['distribution']
            breakdown = '; '.join(f'{label}: {count}' for label, count in zip(labels, counts)) if counts is not None else 'suppressed or not applicable'
            writer.writerow([generated, safe(workspace), safe(run['snapshot']['title']), run['version'], run['id'],
                             safe(question['prompt']), question.get('points', 1) if run['snapshot']['kind'] == 'quiz' else '',
                             metric['respondents'], metric['denominator'], 'not tracked',
                             safe(breakdown), '' if metric['correct_count'] is None else metric['correct_count'],
                             '' if metric['median_seconds'] is None else metric['median_seconds'], metric['suppressed_below']])
    return ('\ufeff' + buffer.getvalue()).encode('utf-8')


def _module_on(service, kind):
    """Whether the event module that owns this kind of activity is on."""
    record = getattr(service, 'event_record', None)
    return record is None or record.enabled(service, KIND_MODULE.get(kind, 'engagement'))


def availability(service):
    """Which hub activities the event's module switches allow right now."""
    modules = {'quiz': _module_on(service, 'quiz'), 'engagement': _module_on(service, 'poll')}
    record = getattr(service, 'event_record', None)
    judging = record is None or record.enabled(service, 'judging')
    return {'modules': modules, 'quiz_enabled': modules['quiz'], 'judging': judging, 'managed_by': 'event_basics'}


def _require_module(service, kind):
    if not _module_on(service, kind):
        module = KIND_MODULE.get(kind, 'engagement')
        raise Conflict(service.event_record.off_message(module))


def _action_kind(state, action, payload):
    """The activity kind an action works on, or None when it touches no activity."""
    if action in {'configure_questions', 'moderate_question', 'merge_question', 'open_session_rating', 'open_peoples_choice'}:
        return 'survey' if action == 'open_session_rating' else 'poll'
    if action in {'copy_quiz_bank', 'share_leaderboard', 'open_prediction'}:
        return 'quiz'
    if action == 'save':
        return payload.get('kind') if payload.get('kind') in KINDS else None
    if 'activity_id' in payload:
        activity = next((item for item in state['activities'] if item['id'] == payload['activity_id']), None)
        return activity['draft']['kind'] if activity else None
    if 'run_id' in payload:
        run = next((item for item in state['runs'] if item['id'] == payload['run_id']), None)
        return run['snapshot']['kind'] if run else None
    return None


# Actions that stay allowed while a module is off, so staff can still wind
# down and tidy up: close, finish, stop sharing, and edit or archive drafts.
WIND_DOWN = frozenset({'finish_run', 'close_question', 'stop_autopilot', 'pause_question', 'reveal_question', 'archive_draft'})


def _agenda_item(service, agenda_item_id):
    import event_commands
    item = next((entry for entry in event_commands._agenda_items(getattr(service, 'CONTENT', None) or {})
                 if entry['id'] == agenda_item_id), None)
    if not item:
        raise Conflict('Choose a session from the agenda.')
    return item


def persist(service, action, payload, *, expected_revision):
    """Apply one catalog operation atomically in the selected event workspace.

    Authorization, audit and idempotency remain the responsibility of the
    future command adapter. SQLite is supported for a single app instance.
    """
    _validate_command(action, payload)
    db = service.DB
    with service.LOCK, database.named_lock(db, 'engagement-catalog'), db:
        state = _read(db, KEY, empty())
        result = _apply(state, action, payload, expected_revision, db)
        _write(db, KEY, state)
        return result


OPERATOR_ACTIONS = frozenset({'open_run', 'finish_run', 'open_question', 'close_question',
    'pause_question', 'resume_question', 'extend_question', 'resend_question',
    'reveal_question', 'share_hall', 'share_leaderboard', 'start_autopilot', 'skip_question', 'stop_autopilot'})


def execute(service, action, payload, *, expected_revision, request_id, identity):
    """Authorize and atomically persist an audited, replay-safe command.

    identity must originate from the server's authenticated session, never
    directly from a request body. This is not yet an HTTP or MCP endpoint.
    """
    if not isinstance(identity, dict) or identity.get('dashboard', identity.get('role')) not in {'admin', 'organizer', 'desk', 'operator'} or not identity.get('credential_id') or (identity.get('impersonation') or {}).get('mode') == 'preview':
        raise PermissionError('Organizer access is required.')
    if identity.get('dashboard', identity.get('role')) == 'operator' and action not in OPERATOR_ACTIONS:
        raise PermissionError('This action requires Organizer access.')
    _validate_command(action, payload)
    if not isinstance(request_id, str) or not re.fullmatch(r'[0-9a-f]{32}', request_id):
        raise ValueError('Provide a unique request ID.')
    actor = identity.get('actor') or identity
    fingerprint = hashlib.sha256(json.dumps({'action': action, 'payload': payload,
        'revision': expected_revision, 'actor': actor.get('credential_id', ''),
        'effective': identity['credential_id']}, sort_keys=True, separators=(',', ':'), ensure_ascii=True).encode()).hexdigest()
    db = service.DB
    with service.LOCK, database.named_lock(db, 'engagement-catalog'), db:
        receipt_key = f'{RECEIPTS_KEY}:{request_id}'
        receipt = _read(db, receipt_key, None)
        if receipt is None:
            receipt = _read(db, RECEIPTS_KEY, {}).get(request_id)
        if receipt is not None:
            if receipt['fingerprint'] != fingerprint:
                raise Conflict('Request ID was already used for a different operation.')
            return deepcopy(receipt['result'])
        state = _read(db, KEY, empty())
        if action in {'open_question','resend_question','open_peoples_choice','open_prediction','start_autopilot'} and os.environ.get('EVENTMARSHAL_ENGAGEMENT_V2') == '1' and _legacy_delivery_open(db):
            raise Conflict('Close the existing quiz or audience question before starting an Engagement Hub question.')
        kind = _action_kind(state, action, payload)
        if kind and action not in WIND_DOWN and not (action == 'share_hall' and payload.get('share') is False) \
                and not (action == 'share_leaderboard' and payload.get('show') == 'off'):
            _require_module(service, kind)
        applied = payload
        if action == 'open_session_rating':
            applied = {**payload, 'agenda_item': _agenda_item(service, payload.get('agenda_item_id'))}
        if action == 'open_peoples_choice' or (action == 'open_run' and (next(
                (item for item in state['activities'] if item['id'] == payload.get('activity_id')), None) or {}
                ).get('draft', {}).get('peoples_choice')):
            if not service.event_record.enabled(service, 'judging'):
                raise Conflict('People’s Choice needs Judging. Turn on Judging in Event basics.')
        if action in {'open_prediction', 'resolve_prediction'} and not service.event_record.enabled(service, 'judging'):
            raise Conflict('Predictions need Judging. Turn on Judging in Event basics.')
        if action == 'open_peoples_choice':
            applied = {**payload, 'finalists': finalists_for_vote(service)}
        if action == 'open_prediction':
            if payload.get('about') not in PREDICTIONS:
                raise ValueError('Choose a Final winner or top scenario prediction.')
            applied = {**payload, 'choices': prediction_options(service, payload['about'])}
        if action == 'resolve_prediction':
            applied = {**payload, 'keys': prediction_keys(service, _find_run(state, payload.get('run_id')))}
        if action == 'share_leaderboard' and payload.get('show') != 'off':
            applied = {**payload, 'rows': standings(state, _participant_names(service, state))}
        result = _apply(state, action, applied, expected_revision, db)
        _write(db, KEY, state)
        _write(db, receipt_key, {'fingerprint': fingerprint, 'result': result})
        profile = identity.get('impersonation') or {}
        db.execute('''INSERT INTO audit(ts,actor,action,detail,actor_credential,actor_label,
                      effective_credential,effective_role,profile_id,impersonation_mode)
                      VALUES(?,?,?,?,?,?,?,?,?,?)''',
                   (time.time(), identity.get('dashboard') or identity.get('role', ''), 'engagement-' + action,
                    request_id, actor.get('credential_id',''), actor.get('label',''),
                    identity['credential_id'], identity.get('role',''), profile.get('id',''), profile.get('mode','')))
    _alert(service, action, kind, payload, result, state)
    return deepcopy(result)


def _alert(service, action, kind, payload, result, state):
    """Tell participants' devices that something opened, as the old quiz and
    audience questions do. An alert never blocks or undoes the command."""
    push = getattr(service, 'event_push', None)
    opens_survey = action == 'open_session_rating' or (action == 'open_run' and (kind == 'survey' or payload.get('test')))
    if push is None or not (opens_survey or action in {'open_question', 'resend_question', 'open_peoples_choice', 'open_prediction'}
                                            or (action == 'start_autopilot' and payload.get('at') is None)
                                            or (action == 'skip_question' and len(result.get('delivered_question_ids', [])) == 1
                                                and result['delivery']['status'] == 'open')):
        return
    run_id = payload.get('run_id') or (result or {}).get('id')
    run = next((item for item in state.get('runs', []) if item['id'] == run_id), None)
    # Alerts reach participants' phones only; a guest-only activity sends none.
    if run is None or 'participant' not in run['snapshot'].get('audiences', ['participant']):
        return
    duration = payload.get('duration', 15) if action in {'open_question', 'resend_question'} else None
    finalists = ((run['snapshot'].get('peoples_choice') or {}).get('pairs')
                 or (run['snapshot'].get('prediction') or {}).get('excluded') or [])
    try:
        push.enqueue(service, 'question' if kind == 'quiz' else 'audience',
                     ttl=min(300, duration) if isinstance(duration, int) and duration > 0 else 300,
                     **({'recipients': lambda credential, pair: pair not in finalists} if finalists else {}))
    except Exception:  # noqa: BLE001 - alerts are best effort
        pass


def answer(service, run_id, delivery_id, choice, *, identity, survey=False):
    """Submit using a server-authenticated participant or individual guest session.
    With survey=True, choice holds every answer to a survey, keyed by question."""
    if (not isinstance(identity, dict) or identity.get('role') not in {'participant','guest'}
            or (identity.get('impersonation') or {}).get('mode') == 'preview'):
        raise PermissionError('An individual attendee session is required.')
    audience = identity['role']
    principal = identity.get('credential_id') if audience == 'participant' else ('guest:' + identity['digest'] if identity.get('digest') else None)
    if not principal:
        raise PermissionError('An individual attendee session is required.')
    db = service.DB
    with service.LOCK:
        try:
            with database.named_lock(db, 'engagement-catalog'), db:
                state = _read_shared(db)
                run = _find_run(state, run_id)
                if audience not in run['snapshot'].get('audiences', ['participant']):
                    raise PermissionError('This activity is not open to your audience.')
                if voting_excluded(run, identity):
                    raise PermissionError('Finalist teams do not answer this question.')
                _require_module(service, run['snapshot']['kind'])
                receipt = (submit_survey(state, run_id, principal, choice) if survey
                           else submit_survey_guard(run) or submit_answer(state, run_id, delivery_id, principal, choice))
                if audience == 'participant' and run['snapshot']['kind'] == 'quiz' and identity.get('pair'):
                    # Where this person sits on the roster, so the leaderboard can name them.
                    state.setdefault('players', {})[principal] = {'pair': identity['pair'], 'member': identity.get('member') or 1}
                raw = _write_shared(db, state)
        except BaseException:
            # The shared copy may hold a change that was never saved.
            _forget_shared()
            raise
        _PARSED.update(raw=raw, state=state)
        return receipt


def handle(service, handler, path, body=None):
    """Experimental, explicitly enabled Organizer and participant adapters."""
    if path not in {DESK, ADMIN_SETTINGS, LEGACY_PREVIEW, ANALYTICS_CSV, SURVEY_CSV, PLAYER, SHARED_PLAYER, QUESTIONS} or os.environ.get('EVENTMARSHAL_ENGAGEMENT_V2') != '1':
        return False
    identity = service.event_access.session(service, handler.headers)
    if not identity:
        handler.send(401, {'error': 'Sign in to continue.'})
        return True
    role = identity.get('dashboard', identity.get('role'))
    if path == ADMIN_SETTINGS:
        # Quiz availability is the Quiz switch in Event basics; this route only reports it.
        if role != 'admin' or identity.get('impersonation'):
            handler.send(403, {'error':'Admin access is required.'})
        elif body is not None:
            handler.send(405, {'error':'Turn quizzes on or off with the Quiz switch in Event basics.'})
        else:
            handler.send(200, availability(service))
        return True
    if path == QUESTIONS:
        audience = identity.get('role')
        if audience not in {'participant', 'guest'}:
            handler.send(403, {'error':'Participant or guest access is required.'})
            return True
        try:
            if audience == 'participant':
                assignment = service.event_access.participant_assignment(service, identity)
                if not assignment or not assignment['name'].strip():
                    raise Conflict('Your participant assignment is unavailable.')
                principal = 'participant:' + identity['credential_id']
            else:
                digest = identity.get('digest')
                if not digest:
                    raise PermissionError('An individual guest session is required.')
                principal = 'guest:' + digest
            if body is not None:
                if (identity.get('impersonation') or {}).get('mode') == 'preview':
                    raise PermissionError('This profile is a read-only preview.')
                _require_module(service, 'poll')
                if not isinstance(body, dict) or set(body) not in ({'text','request_id'}, {'question_id','upvote'}):
                    raise ValueError('Use the supported question fields.')
                db = service.DB
                with service.LOCK, database.named_lock(db, 'engagement-catalog'), db:
                    state = _read(db, KEY, empty())
                    receipt = (ask_question(state, principal, audience, body['text'], body['request_id'])
                               if 'text' in body else vote_question(state, body['question_id'], principal, audience, body['upvote']))
                    _write(db, KEY, state)
                handler.send(200, {'receipt':receipt})
                return True
            with service.LOCK:
                state = _read(service.DB, KEY, empty())
            visible_ids = {item['id'] for item in state.get('qa', []) if item['status'] in {'approved','answered'}}
            own = [{**{key:item[key] for key in ('id','text','status','answer','created_at') if key in item},
                    **({'merged_into':item['merged_into']} if item.get('merged_into') in visible_ids else {})}
                   for item in state.get('qa', []) if item['principal'] == principal]
            enabled = (_module_on(service, 'poll') and
                       state.get('qa_settings', {}).get('participants' if audience == 'participant' else 'guests', False))
            handler.send(200, {'enabled':enabled, 'questions':public_questions(state, principal=principal), 'own':own})
        except PermissionError as error:
            handler.send(403, {'error':str(error)})
        except Conflict as error:
            handler.send(409, {'error':str(error)})
        except ValueError as error:
            handler.send(400, {'error':str(error)})
        return True
    if path in {PLAYER, SHARED_PLAYER}:
        audience = identity.get('role')
        if audience not in ({'participant'} if path == PLAYER else {'participant','guest'}):
            handler.send(403, {'error': 'Attendee access is required.'})
            return True
        try:
            if audience == 'participant':
                assignment = service.event_access.participant_assignment(service, identity)
                if not assignment or not assignment['name'].strip():
                    raise Conflict('Your participant assignment is unavailable.')
                principal = identity['credential_id']
            else:
                if not identity.get('digest'):
                    raise PermissionError('An individual guest session is required.')
                principal = 'guest:' + identity['digest']
            if body is not None:
                if isinstance(body, dict) and set(body) == {'run_id', 'answers'}:
                    receipt = answer(service, body['run_id'], None, body['answers'], identity=identity, survey=True)
                    handler.send(200, {'receipt': receipt})
                    return True
                if not isinstance(body, dict) or set(body) != {'run_id', 'delivery_id', 'choice'}:
                    raise ValueError('Use the supported answer fields.')
                receipt = answer(service, body['run_id'], body['delivery_id'], body['choice'], identity=identity)
                handler.send(200, {'receipt': receipt})
                return True
            modules = {kind: _module_on(service, kind) for kind in KINDS}
            with service.LOCK:
                state = _read_shared(service.DB)
                surveys = [survey_view(item, principal) for item in state['runs']
                           if self_paced(item) and survey_open(item)
                           and audience in item['snapshot'].get('audiences', ['participant'])
                           and modules[item['snapshot']['kind']]]
                candidates = [run for run in state['runs'] if run['status'] == 'open' and run.get('delivery')
                              and modules.get(run['snapshot']['kind'], False)]
                run = max(candidates, key=lambda item: item['delivery']['opened_at']) if candidates else None
                if run and (audience not in run['snapshot'].get('audiences', ['participant'])
                            or voting_excluded(run, identity)):
                    run = None
                own = next((run.get('responses', {}).get(item['id'], {}).get(principal)
                    for item in [*run.get('deliveries', []), run['delivery']]
                    if item.get('question_id') == run['active_question_id'] and
                    principal in run.get('responses', {}).get(item['id'], {})), None) if run else None
                payload = deepcopy({'question': player_view(run, principal=principal) if run else None,
                                    'answered': bool(own), 'selection': own['choice'] if own else None,
                                    'surveys': surveys,
                                    'score': player_score(state, principal, audience) if modules['quiz'] else None,
                                    'now': time.time()})
            handler.send(200, payload)
        except PermissionError as error:
            handler.send(403, {'error': str(error)})
        except Conflict as error:
            handler.send(409, {'error': str(error)})
        except ValueError as error:
            handler.send(400, {'error': str(error)})
        return True
    if role == 'operator' and path != DESK:
        handler.send(403, {'error':'This action requires Organizer access.'})
        return True
    if role not in {'admin', 'organizer', 'desk', 'operator'}:
        handler.send(403, {'error': 'Organizer access is required.'})
        return True
    if path == ANALYTICS_CSV:
        if body is not None:
            handler.send(405, {'error':'Download analytics with GET.'})
            return True
        try:
            query = parse_qs(urlparse(handler.path).query, keep_blank_values=True, strict_parsing=True)
            if set(query) - {'run_id'} or any(len(value) != 1 for value in query.values()):
                raise ValueError('Use a single run filter.')
            run_id = query.get('run_id', [None])[0]
            if run_id is not None and not re.fullmatch(r'[0-9a-f]{32}', run_id):
                raise ValueError('Choose a valid run.')
            with service.LOCK:
                state = _read(service.DB, KEY, empty())
            data = analytics_csv(state, service.WORKSPACE.mode if service.WORKSPACE else 'local', run_id)
            handler.send(200, data, 'text/csv', {'Content-Disposition':'attachment; filename=engagement-analytics.csv'})
        except Conflict as error:
            handler.send(409, {'error':str(error)})
        except ValueError as error:
            handler.send(400, {'error':str(error)})
        return True
    if path == SURVEY_CSV:
        if body is not None:
            handler.send(405, {'error':'Download survey answers with GET.'})
            return True
        try:
            query = parse_qs(urlparse(handler.path).query, keep_blank_values=True, strict_parsing=True)
            run_id = query.get('run_id', [''])
            if set(query) != {'run_id'} or len(run_id) != 1 or not re.fullmatch(r'[0-9a-f]{32}', run_id[0]):
                raise ValueError('Choose one survey run.')
            with service.LOCK:
                state = _read(service.DB, KEY, empty())
            data = survey_csv(state, service.WORKSPACE.mode if service.WORKSPACE else 'local', run_id[0])
            handler.send(200, data, 'text/csv', {'Content-Disposition':'attachment; filename=survey-answers.csv'})
        except Conflict as error:
            handler.send(409, {'error':str(error)})
        except ValueError as error:
            handler.send(400, {'error':str(error)})
        return True
    if path == LEGACY_PREVIEW:
        if body is not None:
            handler.send(405, {'error':'Read the compatibility inventory with GET.'})
        else:
            try:
                with service.LOCK:
                    result = legacy_preview(service.DB)
                handler.send(200, result)
            except ValueError as error:
                handler.send(409, {'error':str(error)})
        return True
    if body is not None and (identity.get('impersonation') or {}).get('mode') == 'preview':
        handler.send(403, {'error': 'This profile is a read-only preview.'})
        return True
    try:
        if body is not None:
            if not isinstance(body, dict) or set(body) != {'action', 'revision', 'request_id', 'payload'}:
                raise ValueError('Use the supported command fields.')
            execute(service, body['action'], body['payload'], expected_revision=body['revision'],
                    request_id=body['request_id'], identity=identity)
        with service.LOCK:
            state = _read_shared(service.DB)
            view = operator_view(state) if role == 'operator' else desk_view(state)
            if role != 'operator':
                view['leaderboard'] = leaderboard_rows(service, state)
        view.update(availability(service))
        if role != 'operator':
            import event_commands
            view['sessions'] = [{key: item.get(key, '') for key in ('id', 'time', 'title')}
                                for item in event_commands._agenda_items(getattr(service, 'CONTENT', None) or {})]
        handler.send(200, view)
    except PermissionError as error:
        handler.send(403, {'error': str(error)})
    except Conflict as error:
        handler.send(409, {'error': str(error)})
    except ValueError as error:
        handler.send(400, {'error': str(error)})
    return True
