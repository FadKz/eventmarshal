"""Predictions in the Engagement Hub, as in the previous quiz: the Final winner
(finalist teams cannot answer) and the top preliminary scenario, scored only
once the organizer resolves them from published results, and only while
Judging is on."""
import unittest
from unittest.mock import patch

import engagement_catalog as catalog
import event_record
import test_workspace_routes as workspace
from test_engagement_surveys import ORGANIZER


class Predictions(unittest.TestCase):
    def setUp(self):
        self.fixture = workspace.WorkspaceRoutes('test_event_configuration_is_admin_only_and_context_bound')
        self.fixture.setUp(); self.addCleanup(self.fixture.doCleanups)
        flag = patch.dict('os.environ', {'EVENTMARSHAL_ENGAGEMENT_V2': '1'}); flag.start(); self.addCleanup(flag.stop)
        self.service = workspace.S
        self.request = iter(range(1, 10**6))
        self.final = {'status': 'pitch', 'pairs': [2, 3, 4], 'run_id': 'final-1'}
        final = patch.object(self.service.final_event, 'get', side_effect=lambda s: dict(self.final))
        final.start(); self.addCleanup(final.stop)
        push = patch.object(self.service.event_push, 'enqueue'); push.start(); self.addCleanup(push.stop)
        self.voter = self.fixture.login(self.fixture.issue('participant', pair=1, member=1))

    def execute(self, action, payload):
        state = self.service.kv_get(catalog.KEY) or catalog.empty()
        return catalog.execute(self.service, action, payload, expected_revision=state['revision'],
                               request_id='%032x' % next(self.request), identity=ORGANIZER)

    def answer(self, run, choice):
        delivery = self.fixture.get('/api/participant/engagement', cookie=self.voter)[0]['question']['delivery']['id']
        self.fixture.post('/api/participant/engagement', {'run_id': run['id'], 'delivery_id': delivery, 'choice': choice},
                          cookie=self.voter)

    def score(self):
        return catalog.quiz_totals(self.service.kv_get(catalog.KEY)).get(next(iter(
            self.service.kv_get(catalog.KEY).get('players', {}))), {})

    def test_the_final_winner_prediction_scores_after_the_final_is_published(self):
        with self.assertRaisesRegex(catalog.Conflict, 'after announcing the finalists'):
            self.execute('open_prediction', {'about': 'final'})
        self.final['status'] = 'ready'
        run = self.execute('open_prediction', {'about': 'final', 'points': 4})
        question = run['snapshot']['questions'][0]
        self.assertEqual((question['options'], question['points'], question['correct']), (['Team 2', 'Team 3', 'Team 4'], 4, []))
        self.answer(run, 1)
        self.execute('close_question', {'run_id': run['id']})
        with self.assertRaisesRegex(catalog.Conflict, 'Resolve the prediction'):
            self.execute('reveal_question', {'run_id': run['id']})
        with self.assertRaisesRegex(catalog.Conflict, 'Publish the confirmed Final winners'):
            self.execute('resolve_prediction', {'run_id': run['id']})
        self.final.update(status='completed', published_rows=[{'pair': 3, 'rank': 1}, {'pair': 2, 'rank': 2}])
        resolved = self.execute('resolve_prediction', {'run_id': run['id']})
        self.assertEqual(resolved['delivery']['status'], 'revealed')
        self.assertEqual(self.score(), {'earned': 4, 'available': 4})
        # A changed Final lineup can't resolve an older prediction.
        self.final.update(status='ready', run_id='final-2')
        again = self.execute('open_prediction', {'about': 'final'})
        self.execute('close_question', {'run_id': again['id']})
        self.final.update(status='completed', run_id='final-3')
        with self.assertRaisesRegex(catalog.Conflict, 'lineup changed'):
            self.execute('resolve_prediction', {'run_id': again['id']})

    def test_finalists_cannot_predict_their_own_final(self):
        self.final = {'status': 'ready', 'pairs': [1, 2], 'run_id': 'final-1'}
        run = self.execute('open_prediction', {'about': 'final'})
        self.assertIsNone(self.fixture.get('/api/participant/engagement', cookie=self.voter)[0]['question'])
        delivery = self.service.kv_get(catalog.KEY)['runs'][-1]['delivery']['id']
        self.fixture.post('/api/participant/engagement', {'run_id': run['id'], 'delivery_id': delivery, 'choice': 0},
                          cookie=self.voter, status=403)

    def test_the_top_scenario_prediction_accepts_any_tied_winner(self):
        scenarios = [{'id': 'alpha', 'name': 'Alpha'}, {'id': 'beta', 'name': 'Beta'}, {'id': 'gamma', 'name': 'Gamma'}]
        with patch.dict(self.service.CONTENT, {'scenarios': scenarios}):
            run = self.execute('open_prediction', {'about': 'scenario'})
            self.assertEqual(run['snapshot']['questions'][0]['options'], ['Alpha', 'Beta', 'Gamma'])
            self.answer(run, 1)
            self.execute('close_question', {'run_id': run['id']})
            rows = [{'scenario': 'alpha', 'total': 10}, {'scenario': 'beta', 'total': 12}, {'scenario': 'beta', 'total': 8},
                    {'scenario': 'gamma', 'total': 7}]
            with patch.object(self.service, 'leaderboard', return_value=rows), \
                    patch.object(self.service, 'public_mode', return_value='hidden'):
                with self.assertRaisesRegex(catalog.Conflict, 'Release preliminary results'):
                    self.execute('resolve_prediction', {'run_id': run['id']})
                self.service.kv_set('reveal', 'scores')
                resolved = self.execute('resolve_prediction', {'run_id': run['id']})
        self.assertEqual(resolved['snapshot']['questions'][0]['correct'], [0, 1])
        self.assertEqual(self.score()['earned'], 2)

    def test_only_with_judging_on(self):
        self.final['status'] = 'ready'
        off = patch.object(event_record, 'enabled', side_effect=lambda s, module: module != 'judging')
        off.start(); self.addCleanup(off.stop)
        with self.assertRaisesRegex(catalog.Conflict, 'Predictions need Judging'):
            self.execute('open_prediction', {'about': 'final'})


if __name__ == '__main__':
    unittest.main()
