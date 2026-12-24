"""Surveys, 0 to 10 scores and session ratings in the Engagement Hub, and the
event record switches that gate each kind of activity."""
import types
import unittest
from unittest.mock import patch

import engagement_catalog as catalog
import event_commands
import event_record
import test_workspace_routes as workspace

ORGANIZER = {'role': 'organizer', 'credential_id': 'organizer'}


def survey(state, questions=None, **fields):
    questions = questions or [
        {'type': 'nps', 'prompt': 'How likely are you to recommend this event?', 'required': True},
        {'type': 'rating', 'prompt': 'Rate the venue'},
        {'type': 'single', 'prompt': 'Which day suits you?', 'options': ['Monday', 'Friday']},
        {'type': 'text', 'prompt': 'Anything else?'}]
    draft = catalog.save_draft(state, {'title': 'After the event', 'kind': 'survey', 'questions': questions,
                                       'audiences': ['participant', 'guest'], **fields},
                               expected_revision=state['revision'])
    catalog.publish(state, draft['id'], expected_revision=state['revision'])
    return catalog.open_run(state, draft['id'], 1, expected_revision=state['revision'])


class SurveyModel(unittest.TestCase):
    def test_survey_questions_are_unscored_and_only_surveys_take_required_or_a_session(self):
        state = catalog.empty()
        with self.assertRaises(ValueError):
            survey(state, [{'type': 'single', 'prompt': 'Q?', 'options': ['A', 'B'], 'correct': [0]}])
        with self.assertRaises(ValueError):
            catalog.save_draft(state, {'title': 'Poll', 'kind': 'poll', 'questions': [
                {'type': 'rating', 'prompt': 'Rate', 'required': True}]}, expected_revision=0)
        with self.assertRaises(ValueError):
            catalog.save_draft(state, {'title': 'Poll', 'kind': 'poll', 'agenda_item_id': 'a' * 32, 'questions': [
                {'type': 'rating', 'prompt': 'Rate'}]}, expected_revision=0)
        with self.assertRaises(ValueError):
            catalog.save_draft(state, {'title': 'Quiz', 'kind': 'quiz', 'questions': [
                {'type': 'nps', 'prompt': 'Score'}]}, expected_revision=0)
        run = survey(state)
        self.assertEqual([q.get('required') for q in run['snapshot']['questions']], [True, False, False, False])

    def test_one_submission_per_person_with_required_answers_and_safe_retries(self):
        state = catalog.empty()
        run = survey(state)
        nps, rating, choice, text = [q['id'] for q in run['snapshot']['questions']]
        with self.assertRaisesRegex(ValueError, 'required'):
            catalog.submit_survey(state, run['id'], 'p1', {rating: 4})
        with self.assertRaises(ValueError):
            catalog.submit_survey(state, run['id'], 'p1', {nps: 11})
        with self.assertRaises(ValueError):
            catalog.submit_survey(state, run['id'], 'p1', {nps: 9, 'other': 1})
        receipt = catalog.submit_survey(state, run['id'], 'p1', {nps: 9, rating: 4, text: '  '})
        self.assertEqual(catalog.submit_survey(state, run['id'], 'p1', {nps: 9, rating: 4}), receipt)
        with self.assertRaises(catalog.Conflict):
            catalog.submit_survey(state, run['id'], 'p1', {nps: 3})
        view = catalog.survey_view(state['runs'][0], 'p1')
        self.assertTrue(view['submitted'])
        self.assertEqual(view['answers'], {nps: 9, rating: 4})
        self.assertFalse(catalog.survey_view(state['runs'][0], 'p2')['submitted'])
        # Surveys are self-paced: no live questions, no single answers.
        with self.assertRaises(catalog.Conflict):
            catalog.open_question(state, run['id'], nps, expected_revision=state['revision'])
        with self.assertRaises(catalog.Conflict):
            catalog.submit_survey_guard(state['runs'][0])
        catalog.finish_run(state, run['id'], expected_revision=state['revision'])
        with self.assertRaises(catalog.Conflict):
            catalog.submit_survey(state, run['id'], 'p2', {nps: 5})

    def test_results_are_aggregate_and_suppressed_until_five_people_answer(self):
        state = catalog.empty()
        run = survey(state)
        nps, rating, choice, text = [q['id'] for q in run['snapshot']['questions']]
        scores = [10, 9, 8, 6, 3]
        for index, score in enumerate(scores[:4]):
            catalog.submit_survey(state, run['id'], 'p%d' % index, {nps: score, rating: 5, choice: 1, text: 'Private note %d' % index})
        early = catalog.desk_view(state)['runs'][0]
        self.assertEqual(early['respondents'], 4)
        self.assertEqual(early['question_analytics'][0]['distribution'], None)
        self.assertNotIn('nps', early['question_analytics'][0])
        catalog.submit_survey(state, run['id'], 'p4', {nps: scores[4], rating: 3})
        view = catalog.desk_view(state)
        self.assertNotIn('survey_responses', str(view))
        self.assertNotIn('Private note', str(view))
        metrics = view['runs'][0]['question_analytics']
        self.assertEqual(metrics[0]['nps'], 0)          # 2 promoters, 2 detractors of 5
        self.assertEqual(metrics[0]['distribution'][10], 1)
        self.assertEqual(metrics[1]['average'], 4.6)
        self.assertEqual(metrics[2]['respondents'], 4)
        self.assertIsNone(metrics[2]['distribution'])
        self.assertIsNone(metrics[3]['distribution'])
        exported = catalog.survey_csv(state, 'live', run['id']).decode('utf-8-sig').splitlines()
        self.assertEqual(len(exported), 6)
        self.assertIn('Friday', exported[1])
        self.assertIn('Private note 0', exported[1])
        self.assertNotIn('p0', '\n'.join(exported))
        self.assertIn('0: 0; 1: 0', catalog.analytics_csv(state, 'live').decode('utf-8-sig'))

    def test_nps_poll_question_reveals_a_0_to_10_distribution(self):
        state = catalog.empty()
        draft = catalog.save_draft(state, {'title': 'Pulse', 'kind': 'poll', 'questions': [
            {'type': 'nps', 'prompt': 'How likely are you to recommend us?'}]}, expected_revision=0)
        catalog.publish(state, draft['id'], expected_revision=1)
        run = catalog.open_run(state, draft['id'], 1, expected_revision=2)
        question = run['snapshot']['questions'][0]['id']
        opened = catalog.open_question(state, run['id'], question, expected_revision=3, duration=None)
        for index in range(5):
            catalog.submit_answer(state, run['id'], opened['delivery']['id'], 'p%d' % index, index * 2 + 1)
        with self.assertRaises(ValueError):
            catalog.submit_answer(state, run['id'], opened['delivery']['id'], 'p9', -1)
        catalog.close_question(state, run['id'], expected_revision=4)
        catalog.reveal_question(state, run['id'], expected_revision=5)
        catalog.share_hall(state, run['id'], True, expected_revision=6)
        hall = catalog.hall_view(state)
        self.assertEqual(hall['options'], catalog.NPS_LABELS)
        self.assertEqual(sum(hall['distribution']), 5)
        self.assertEqual(catalog.desk_view(state)['runs'][0]['analytics']['nps'], -40)

    def test_session_rating_is_reused_per_agenda_item_and_rolled_up(self):
        state = catalog.empty()
        item = {'id': 'b' * 32, 'title': 'Keynote'}
        run = catalog.open_session_rating(state, item, None, expected_revision=0)
        self.assertEqual(run['snapshot']['title'], 'Rate: Keynote')
        self.assertEqual(run['snapshot']['agenda_item_id'], item['id'])
        self.assertEqual(run['snapshot']['audiences'], ['participant', 'guest'])
        with self.assertRaises(catalog.Conflict):
            catalog.open_session_rating(state, item, None, expected_revision=state['revision'])
        rating = run['snapshot']['questions'][0]['id']
        for index, value in enumerate([5, 4, 4]):
            catalog.submit_survey(state, run['id'], 'p%d' % index, {rating: value})
        catalog.finish_run(state, run['id'], expected_revision=state['revision'])
        again = catalog.open_session_rating(state, item, None, expected_revision=state['revision'])
        self.assertEqual(again['activity_id'], run['activity_id'])
        self.assertEqual(again['version'], 1)
        for index, value in enumerate([3, 4]):
            catalog.submit_survey(state, again['id'], 'q%d' % index, {rating: value})
        ratings = catalog.session_ratings(state)
        self.assertEqual(ratings, [{'agenda_item_id': item['id'], 'title': 'Rate: Keynote', 'respondents': 5,
                                    'suppressed_below': 5, 'average': 4.0}])
        guests_only = catalog.open_session_rating(state, {'id': 'c' * 32, 'title': ''}, ['guest'],
                                                  expected_revision=state['revision'])
        self.assertEqual(guests_only['snapshot']['title'], 'Rate: this session')

    def test_each_kind_follows_its_event_module(self):
        switches = {'quiz': False, 'engagement': True}
        record = types.SimpleNamespace(enabled=lambda s, module: switches[module],
                                       off_message=lambda module: module + ' is off')
        service = types.SimpleNamespace(event_record=record)
        catalog._require_module(service, 'poll')
        catalog._require_module(service, 'survey')
        with self.assertRaisesRegex(catalog.Conflict, 'quiz is off'):
            catalog._require_module(service, 'quiz')
        switches.update(quiz=True, engagement=False)
        with self.assertRaisesRegex(catalog.Conflict, 'engagement is off'):
            catalog._require_module(service, 'survey')
        self.assertTrue(catalog._module_on(types.SimpleNamespace(), 'survey'))


class SurveyHTTP(unittest.TestCase):
    def setUp(self):
        self.fixture = workspace.WorkspaceRoutes('test_event_configuration_is_admin_only_and_context_bound')
        self.fixture.setUp(); self.addCleanup(self.fixture.doCleanups)
        flag = patch.dict('os.environ', {'EVENTMARSHAL_ENGAGEMENT_V2': '1'}); flag.start(); self.addCleanup(flag.stop)
        self.service = workspace.S
        self.request = iter(range(1, 10**6))

    def execute(self, action, payload):
        state = self.service.kv_get(catalog.KEY) or catalog.empty()
        return catalog.execute(self.service, action, payload, expected_revision=state['revision'],
                               request_id='%032x' % next(self.request), identity=ORGANIZER)

    def modules(self, **switches):
        record = event_record.get(self.service)
        event_record.save(self.service, {'modules': switches}, record['revision'], 'test')

    def test_attendees_answer_a_session_rating_and_staff_download_anonymous_rows(self):
        participant = self.fixture.login(self.fixture.issue('participant', pair=1, member=1))
        guest = self.fixture.login(workspace.S.CFG['guest_password'])
        item = event_commands._agenda_items(self.service.CONTENT)[1]
        run = self.execute('open_session_rating', {'agenda_item_id': item['id']})
        player = self.fixture.get('/api/engagement/player', cookie=guest)[0]
        self.assertIsNone(player['question'])
        [offered] = player['surveys']
        self.assertEqual((offered['id'], offered['submitted']), (run['id'], False))
        rating = offered['questions'][0]['id']
        self.fixture.post('/api/engagement/player', {'run_id': run['id'], 'answers': {rating: 5}}, cookie=guest)
        self.fixture.post('/api/participant/engagement', {'run_id': run['id'], 'answers': {rating: 2}}, cookie=participant)
        self.fixture.post('/api/engagement/player', {'run_id': run['id'], 'answers': {rating: 1}}, cookie=guest, status=409)
        self.assertTrue(self.fixture.get('/api/engagement/player', cookie=guest)[0]['surveys'][0]['submitted'])
        self.fixture.post('/api/engagement/player', {'run_id': run['id'], 'delivery_id': 'x', 'choice': 1},
                          cookie=guest, status=409)
        desk = self.fixture.get('/api/desk/engagement', cookie=self.fixture.admin)[0]
        self.assertEqual(desk['session_ratings'][0]['respondents'], 2)
        self.assertIsNone(desk['session_ratings'][0]['average'])
        code, body, headers = self.fixture.request(
            'GET', '/api/desk/engagement/survey.csv?run_id=' + run['id'], cookie=self.fixture.admin)
        self.assertEqual(code, 200, body)
        text = body.decode('utf-8-sig') if isinstance(body, bytes) else str(body).lstrip('\ufeff')
        self.assertEqual(len(text.splitlines()), 3)
        self.fixture.get('/api/desk/engagement/survey.csv', cookie=self.fixture.admin, status=400)
        self.fixture.get('/api/desk/engagement/survey.csv?run_id=' + run['id'], cookie=guest, status=403)
        with self.assertRaises(catalog.Conflict):
            self.execute('open_session_rating', {'agenda_item_id': 'f' * 32})

    def test_switches_gate_quizzes_polls_surveys_and_the_hub_routes(self):
        guest = self.fixture.login(workspace.S.CFG['guest_password'])
        item = event_commands._agenda_items(self.service.CONTENT)[1]
        self.modules(quiz=True, engagement=False)
        with self.assertRaisesRegex(catalog.Conflict, 'Audience engagement is turned off'):
            self.execute('open_session_rating', {'agenda_item_id': item['id']})
        self.fixture.get('/api/desk/engagement', cookie=self.fixture.admin)
        self.assertFalse(self.fixture.get('/api/engagement/questions', cookie=guest)[0]['enabled'])
        self.modules(quiz=False, engagement=True)
        run = self.execute('open_session_rating', {'agenda_item_id': item['id']})
        with self.assertRaisesRegex(catalog.Conflict, 'Quiz is turned off'):
            self.execute('save', {'title': 'Quiz', 'kind': 'quiz', 'questions': [
                {'type': 'single', 'prompt': 'Q?', 'options': ['A', 'B'], 'correct': [0]}]})
        # Audience engagement cannot go off while a survey is collecting answers.
        self.assertIn('poll or survey', event_record.lock_reason(self.service, 'engagement'))
        self.execute('finish_run', {'run_id': run['id']})
        self.assertEqual(event_record.lock_reason(self.service, 'engagement'), '')
        self.modules(quiz=False, engagement=False)
        result = self.fixture.get('/api/desk/engagement', cookie=self.fixture.admin, status=404)[0]
        self.assertEqual((result['code'], result['module']), ('module_off', 'hub'))
        self.assertIn('Quiz and Audience engagement are turned off', result['error'])
        self.fixture.get('/api/engagement/player', cookie=guest, status=404)
        self.assertFalse(event_record.role_enabled(self.service, 'operator'))
        self.modules(quiz=True)
        self.assertTrue(event_record.role_enabled(self.service, 'operator'))


if __name__ == '__main__':
    unittest.main()
