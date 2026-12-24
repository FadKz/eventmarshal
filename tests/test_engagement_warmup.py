"""Warm-up and post-test sets in the Engagement Hub, as in the previous quiz: the
same questions before and after, the warm-up never scores, the post-test counts
on the leaderboard, and staff see the share of correct answers before and
after for people who took both."""
import unittest
from unittest.mock import patch

import engagement_catalog as catalog
import event_record
import test_workspace_routes as workspace
from test_engagement_surveys import ORGANIZER


def quiz(state):
    draft = catalog.save_draft(state, {'title': 'Pitch basics', 'kind': 'quiz', 'audiences': ['participant', 'guest'], 'questions': [
        {'type': 'single', 'prompt': 'Q1?', 'options': ['A', 'B'], 'correct': [0], 'points': 2},
        {'type': 'single', 'prompt': 'Q2?', 'options': ['A', 'B'], 'correct': [1], 'points': 3}]},
        expected_revision=state['revision'])
    catalog.publish(state, draft['id'], expected_revision=state['revision'])
    return draft['id']


class Sets(unittest.TestCase):
    def test_warm_up_then_post_test_scores_only_the_post_test_and_reports_learning(self):
        state = catalog.empty()
        activity = quiz(state)
        with self.assertRaisesRegex(catalog.Conflict, 'warm-up of this quiz before'):
            catalog.open_run(state, activity, 1, expected_revision=state['revision'], test='post')
        warm = catalog.open_run(state, activity, 1, expected_revision=state['revision'], test='warmup', minutes=5)
        q1, q2 = [q['id'] for q in warm['snapshot']['questions']]
        with self.assertRaises(catalog.Conflict):
            catalog.open_question(state, warm['id'], q1, expected_revision=state['revision'])
        with self.assertRaisesRegex(catalog.Conflict, 'Finish the open warm-up'):
            catalog.open_run(state, activity, 1, expected_revision=state['revision'], test='warmup')
        people = ['p%d' % i for i in range(6)]
        for person in people:
            catalog.submit_survey(state, warm['id'], person, {q1: 1, q2: 1})      # half right
        self.assertEqual(catalog.survey_view(state['runs'][0], 'p0')['test'], 'warmup')
        catalog.finish_run(state, warm['id'], expected_revision=state['revision'])
        post = catalog.open_run(state, activity, 1, expected_revision=state['revision'], test='post')
        for person in people:
            catalog.submit_survey(state, post['id'], person, {q1: 0, q2: 1})      # all right
        catalog.submit_survey(state, post['id'], 'guest:x', {q1: 0, q2: 1})
        # Nothing scores while the post-test is open.
        self.assertEqual(catalog.quiz_totals(state)['p0']['earned'] if 'p0' in catalog.quiz_totals(state) else 0, 0)
        catalog.finish_run(state, post['id'], expected_revision=state['revision'])
        totals = catalog.quiz_totals(state)
        self.assertEqual(totals['p0'], {'earned': 5, 'available': 5})
        self.assertNotIn('guest:x', totals)
        self.assertEqual(catalog.player_score(state, 'p0', 'participant'), {'earned': 5, 'available': 5})
        [learned] = catalog.learning(state)
        self.assertEqual((learned['matched'], learned['before'], learned['after']), (6, 50, 100))
        view = catalog.desk_view(state)
        self.assertEqual(view['learning'], [learned])
        self.assertEqual(view['runs'][1]['respondents'], 7)

    def test_few_people_keep_the_learning_figures_hidden_and_only_quizzes_run_as_sets(self):
        state = catalog.empty()
        activity = quiz(state)
        warm = catalog.open_run(state, activity, 1, expected_revision=state['revision'], test='warmup')
        q1 = warm['snapshot']['questions'][0]['id']
        catalog.submit_survey(state, warm['id'], 'p1', {q1: 0})
        catalog.finish_run(state, warm['id'], expected_revision=state['revision'])
        post = catalog.open_run(state, activity, 1, expected_revision=state['revision'], test='post')
        catalog.submit_survey(state, post['id'], 'p1', {q1: 0})
        catalog.finish_run(state, post['id'], expected_revision=state['revision'])
        [learned] = catalog.learning(state)
        self.assertEqual((learned['matched'], learned['before']), (1, None))
        poll = catalog.save_draft(state, {'title': 'Poll', 'kind': 'poll', 'questions': [
            {'type': 'rating', 'prompt': 'Rate'}]}, expected_revision=state['revision'])
        catalog.publish(state, poll['id'], expected_revision=state['revision'])
        with self.assertRaises(ValueError):
            catalog.open_run(state, poll['id'], 1, expected_revision=state['revision'], test='warmup')


class SetsHTTP(unittest.TestCase):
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

    def test_a_participant_answers_the_set_on_their_phone_and_it_holds_the_quiz_switch(self):
        phone = self.fixture.login(self.fixture.issue('participant', pair=1, member=1))
        draft = self.execute('save', {'title': 'Basics', 'kind': 'quiz', 'questions': [
            {'type': 'single', 'prompt': 'Q?', 'options': ['A', 'B'], 'correct': [0]}]})
        self.execute('publish', {'activity_id': draft['id']})
        run = self.execute('open_run', {'activity_id': draft['id'], 'version': 1, 'test': 'warmup', 'minutes': 10})
        [offered] = self.fixture.get('/api/participant/engagement', cookie=phone)[0]['surveys']
        self.assertEqual((offered['test'], offered['id']), ('warmup', run['id']))
        self.fixture.post('/api/participant/engagement', {'run_id': run['id'], 'answers': {offered['questions'][0]['id']: 0}},
                          cookie=phone)
        self.assertIn('quiz', event_record.lock_reason(self.service, 'quiz').lower())
        self.execute('finish_run', {'run_id': run['id']})
        self.assertEqual(event_record.lock_reason(self.service, 'quiz'), '')


if __name__ == '__main__':
    unittest.main()
