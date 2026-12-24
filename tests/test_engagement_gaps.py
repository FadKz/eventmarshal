"""What the old quiz and audience screens did that the Engagement Hub now does
too: phone alerts when something opens, surveys that close on their own, and
copying the old quiz's questions into hub drafts."""
import unittest
from unittest.mock import patch

import engagement_catalog as catalog
import event_commands
import event_quiz
import event_record
import test_workspace_routes as workspace
from test_engagement_surveys import ORGANIZER, survey


class SurveyTimer(unittest.TestCase):
    def test_a_survey_can_close_after_some_minutes(self):
        state = catalog.empty()
        draft = catalog.save_draft(state, {'title': 'Feedback', 'kind': 'survey', 'questions': [
            {'type': 'rating', 'prompt': 'Rate the day'}]}, expected_revision=0)
        catalog.publish(state, draft['id'], expected_revision=state['revision'])
        for bad in (0, 10081, 1.5, True):
            with self.assertRaises(ValueError):
                catalog.open_run(state, draft['id'], 1, expected_revision=state['revision'], minutes=bad)
        with patch('engagement_catalog.time.time', return_value=1000.0):
            run = catalog.open_run(state, draft['id'], 1, expected_revision=state['revision'], minutes=5)
        self.assertEqual(run['closes_at'], 1300.0)
        question = run['snapshot']['questions'][0]['id']
        with patch('engagement_catalog.time.time', return_value=1299.0):
            self.assertTrue(catalog.survey_open(state['runs'][0]))
            catalog.submit_survey(state, run['id'], 'p1', {question: 4})
            self.assertEqual(catalog.survey_view(state['runs'][0], 'p1')['closes_at'], 1300.0)
        with patch('engagement_catalog.time.time', return_value=1301.0):
            self.assertFalse(catalog.survey_open(state['runs'][0]))
            with self.assertRaises(catalog.Conflict):
                catalog.submit_survey(state, run['id'], 'p2', {question: 2})
            # The organizer can still finish the run and download the answers.
            catalog.finish_run(state, run['id'], expected_revision=state['revision'])

    def test_only_surveys_take_a_closing_time(self):
        state = catalog.empty()
        draft = catalog.save_draft(state, {'title': 'Poll', 'kind': 'poll', 'questions': [
            {'type': 'rating', 'prompt': 'Rate'}]}, expected_revision=0)
        catalog.publish(state, draft['id'], expected_revision=state['revision'])
        with self.assertRaises(ValueError):
            catalog.open_run(state, draft['id'], 1, expected_revision=state['revision'], minutes=5)

    def test_an_expired_survey_does_not_hold_the_engagement_switch(self):
        state = catalog.empty()
        survey(state)
        kv = {catalog.KEY: state}.get
        self.assertTrue(event_record._hub_live(kv, ('poll', 'survey')))
        state['runs'][0]['closes_at'] = 1.0
        self.assertFalse(event_record._hub_live(kv, ('poll', 'survey')))


class CopyQuizBank(unittest.TestCase):
    def copy(self, state, edits=None):
        with patch('engagement_catalog._read', side_effect=lambda db, key, default: (
                {'edits': edits or {}} if key == event_quiz.KEY else default)):
            return catalog.copy_quiz_bank(state, object(), expected_revision=state['revision'])

    def test_scored_questions_become_a_quiz_and_the_rest_a_poll_once(self):
        state = catalog.empty()
        bank = event_quiz.current_bank({'edits': {}})
        first_scored = next(q for q in bank if q['type'] in ('mc', 'tf') and q.get('correct'))
        result = self.copy(state, {first_scored['id']: {'prompt': 'Edited by the organizer?'}})
        kinds = {item['kind']: item for item in result['drafts']}
        self.assertEqual(set(kinds), {'quiz', 'poll'})
        quiz = next(a for a in state['activities'] if a['id'] == kinds['quiz']['id'])['draft']
        poll = next(a for a in state['activities'] if a['id'] == kinds['poll']['id'])['draft']
        self.assertEqual(quiz['title'], 'Copied quiz questions')
        self.assertIn('Edited by the organizer?', [q['prompt'] for q in quiz['questions']])
        self.assertTrue(all(q.get('correct') for q in quiz['questions']))
        self.assertTrue(all(not q.get('correct') for q in poll['questions']))
        self.assertEqual(len(quiz['questions']) + len(poll['questions']),
                         sum(q['type'] in ('mc', 'tf') for q in bank))
        # Drafts only: nothing is published or opened.
        self.assertEqual(state['runs'], [])
        with self.assertRaisesRegex(catalog.Conflict, 'already copied'):
            self.copy(state)

    def test_the_command_schema_accepts_the_new_fields(self):
        control = event_commands.ENGAGEMENT_CONTROL
        text = repr(control)
        self.assertIn('copy_quiz_bank', text)
        self.assertIn('minutes', text)


class Alerts(unittest.TestCase):
    def setUp(self):
        self.fixture = workspace.WorkspaceRoutes('test_event_configuration_is_admin_only_and_context_bound')
        self.fixture.setUp(); self.addCleanup(self.fixture.doCleanups)
        flag = patch.dict('os.environ', {'EVENTMARSHAL_ENGAGEMENT_V2': '1'}); flag.start(); self.addCleanup(flag.stop)
        self.service = workspace.S
        self.request = iter(range(1, 10**6))
        self.sent = []
        alert = patch.object(self.service.event_push, 'enqueue',
                             side_effect=lambda s, kind, **kw: self.sent.append((kind, kw.get('ttl'))))
        alert.start(); self.addCleanup(alert.stop)
        record = event_record.get(self.service)
        event_record.save(self.service, {'modules': {'quiz': True, 'engagement': True}}, record['revision'], 'test')

    def execute(self, action, payload):
        state = self.service.kv_get(catalog.KEY) or catalog.empty()
        return catalog.execute(self.service, action, payload, expected_revision=state['revision'],
                               request_id='%032x' % next(self.request), identity=ORGANIZER)

    def run_of(self, kind, audiences, questions):
        draft = self.execute('save', {'title': kind, 'kind': kind, 'audiences': audiences, 'questions': questions})
        self.execute('publish', {'activity_id': draft['id']})
        return self.execute('open_run', {'activity_id': draft['id'], 'version': 1})

    def test_opening_a_question_or_survey_alerts_participants_phones(self):
        quiz = self.run_of('quiz', ['participant'], [
            {'type': 'single', 'prompt': 'Q?', 'options': ['A', 'B'], 'correct': [0]}])
        self.assertEqual(self.sent, [])
        self.execute('open_question', {'run_id': quiz['id'], 'question_id': quiz['snapshot']['questions'][0]['id'],
                                       'duration': 30})
        self.assertEqual(self.sent, [('question', 30)])
        self.execute('close_question', {'run_id': quiz['id']})
        self.execute('finish_run', {'run_id': quiz['id']})
        self.assertEqual(len(self.sent), 1)
        item = event_commands._agenda_items(self.service.CONTENT)[1]
        self.execute('open_session_rating', {'agenda_item_id': item['id']})
        self.assertEqual(self.sent[-1], ('audience', 300))

    def test_guest_only_activities_and_failed_alerts_never_block(self):
        poll = self.run_of('poll', ['guest'], [{'type': 'rating', 'prompt': 'Rate'}])
        self.execute('open_question', {'run_id': poll['id'], 'question_id': poll['snapshot']['questions'][0]['id']})
        self.assertEqual(self.sent, [])
        self.execute('close_question', {'run_id': poll['id']})
        self.execute('finish_run', {'run_id': poll['id']})
        with patch.object(self.service.event_push, 'enqueue', side_effect=RuntimeError('push down')):
            item = event_commands._agenda_items(self.service.CONTENT)[1]
            run = self.execute('open_session_rating', {'agenda_item_id': item['id']})
        self.assertEqual(run['status'], 'open')


if __name__ == '__main__':
    unittest.main()


class SharedCopy(unittest.TestCase):
    """The parsed catalog is reused only while the stored text is unchanged."""
    def setUp(self):
        import sqlite3
        self.db = sqlite3.connect(':memory:')
        self.db.row_factory = sqlite3.Row
        self.db.execute('CREATE TABLE kv(k PRIMARY KEY, v)')
        catalog._forget_shared()
        self.addCleanup(catalog._forget_shared)

    def test_any_other_write_is_seen_and_a_failed_change_is_dropped(self):
        state = catalog.empty()
        survey(state)
        catalog._write(self.db, catalog.KEY, state)
        first = catalog._read_shared(self.db)
        self.assertIs(catalog._read_shared(self.db), first)
        # Another process or an organizer command rewrites the value.
        changed = catalog._read(self.db, catalog.KEY, None)
        changed['revision'] += 1
        catalog._write(self.db, catalog.KEY, changed)
        second = catalog._read_shared(self.db)
        self.assertIsNot(second, first)
        self.assertEqual(second['revision'], changed['revision'])
        # A change that was never saved must not survive in the shared copy.
        second['runs'].clear()
        catalog._forget_shared()
        self.assertEqual(len(catalog._read_shared(self.db)['runs']), 1)
