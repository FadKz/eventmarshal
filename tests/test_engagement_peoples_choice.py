"""People's Choice in the Engagement Hub, as in the previous quiz: one vote for a
finalist team after the Final pitches, no votes from finalist teams, and only
while Judging is on."""
import unittest
from unittest.mock import patch

import engagement_catalog as catalog
import event_record
import test_workspace_routes as workspace
from test_engagement_surveys import ORGANIZER


class PeoplesChoice(unittest.TestCase):
    def setUp(self):
        self.fixture = workspace.WorkspaceRoutes('test_event_configuration_is_admin_only_and_context_bound')
        self.fixture.setUp(); self.addCleanup(self.fixture.doCleanups)
        flag = patch.dict('os.environ', {'EVENTMARSHAL_ENGAGEMENT_V2': '1'}); flag.start(); self.addCleanup(flag.stop)
        self.service = workspace.S
        self.request = iter(range(1, 10**6))
        self.final = {'status': 'pitch', 'pairs': [2, 3, 4]}
        final = patch.object(self.service.final_event, 'get', side_effect=lambda s: dict(self.final))
        final.start(); self.addCleanup(final.stop)
        self.alerts = []
        push = patch.object(self.service.event_push, 'enqueue', side_effect=lambda s, kind, **kw: self.alerts.append(kw))
        push.start(); self.addCleanup(push.stop)

    def execute(self, action, payload):
        state = self.service.kv_get(catalog.KEY) or catalog.empty()
        return catalog.execute(self.service, action, payload, expected_revision=state['revision'],
                               request_id='%032x' % next(self.request), identity=ORGANIZER)

    def modules(self, **switches):
        record = event_record.get(self.service)
        event_record.save(self.service, {'modules': switches}, record['revision'], 'test')

    def test_attendees_vote_once_for_a_finalist_after_the_pitches(self):
        voter = self.fixture.login(self.fixture.issue('participant', pair=1, member=1))
        with self.assertRaisesRegex(catalog.Conflict, 'after the finalist pitches'):
            self.execute('open_peoples_choice', {})
        self.final['status'] = 'review'
        run = self.execute('open_peoples_choice', {})
        question = run['snapshot']['questions'][0]
        self.assertEqual(question['options'], ['Team 2', 'Team 3', 'Team 4'])
        self.assertEqual(question['correct'], [])
        self.assertEqual(run['snapshot']['audiences'], ['participant'])
        with self.assertRaisesRegex(catalog.Conflict, 'already open'):
            self.execute('open_peoples_choice', {})
        view = self.fixture.get('/api/participant/engagement', cookie=voter)[0]
        delivery = view['question']['delivery']['id']
        self.fixture.post('/api/participant/engagement', {'run_id': run['id'], 'delivery_id': delivery, 'choice': 1},
                          cookie=voter)
        self.fixture.post('/api/participant/engagement', {'run_id': run['id'], 'delivery_id': delivery, 'choice': 2},
                          cookie=voter, status=409)
        # Phones of the finalist teams are not alerted.
        recipients = self.alerts[-1]['recipients']
        self.assertTrue(recipients('x', 1))
        self.assertFalse(recipients('x', 3))
        self.execute('close_question', {'run_id': run['id']})
        self.execute('reveal_question', {'run_id': run['id']})
        self.execute('share_hall', {'run_id': run['id'], 'share': True})
        self.assertEqual(catalog.hall_quiz(self.service)['prompt'], catalog.PEOPLES_CHOICE_PROMPT)

    def test_finalist_teams_do_not_vote(self):
        self.final = {'status': 'review', 'pairs': [1, 2]}
        finalist = self.fixture.login(self.fixture.issue('participant', pair=1, member=1))
        run = self.execute('open_peoples_choice', {'audiences': ['participant', 'guest']})
        self.assertIsNone(self.fixture.get('/api/participant/engagement', cookie=finalist)[0]['question'])
        delivery = (self.service.kv_get(catalog.KEY)['runs'][-1]['delivery'])['id']
        result = self.fixture.post('/api/participant/engagement', {'run_id': run['id'], 'delivery_id': delivery,
                                                                   'choice': 0}, cookie=finalist, status=403)[0]
        self.assertIn('Finalist teams', result['error'])
        guest = self.fixture.login(workspace.S.CFG['guest_password'])
        self.fixture.post('/api/engagement/player', {'run_id': run['id'], 'delivery_id': delivery, 'choice': 0}, cookie=guest)
        # Editing the copy keeps the finalists out.
        activity = self.service.kv_get(catalog.KEY)['activities'][-1]
        self.execute('save', {'id': activity['id'], 'title': 'Audience award', 'kind': 'poll',
                              'questions': activity['draft']['questions']})
        self.assertEqual(self.service.kv_get(catalog.KEY)['activities'][-1]['draft']['peoples_choice'], {'pairs': [1, 2]})

    def test_only_with_judging_on(self):
        self.final['status'] = 'completed'
        off = patch.object(event_record, 'enabled', side_effect=lambda s, module: module != 'judging')
        off.start(); self.addCleanup(off.stop)
        with self.assertRaisesRegex(catalog.Conflict, 'needs Judging'):
            self.execute('open_peoples_choice', {})
        desk = self.fixture.get('/api/desk/engagement', cookie=self.fixture.admin)[0]
        self.assertFalse(desk['judging'])


if __name__ == '__main__':
    unittest.main()
