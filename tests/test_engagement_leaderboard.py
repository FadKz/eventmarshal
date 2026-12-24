"""The Engagement Hub's quiz leaderboard, matching the previous quiz: revealed
points only, shared ranks for ties, participants only, and first name with last
initial on the hall."""
import unittest
from unittest.mock import patch

import engagement_catalog as catalog
import event_config
import event_record
import test_workspace_routes as workspace
from test_engagement_surveys import ORGANIZER


def quiz(state, questions=2, audiences=('participant', 'guest')):
    draft = catalog.save_draft(state, {'title': 'Quiz', 'kind': 'quiz', 'audiences': list(audiences), 'questions': [
        {'type': 'single', 'prompt': 'Q%d?' % i, 'options': ['A', 'B'], 'correct': [0], 'points': i + 1}
        for i in range(questions)]}, expected_revision=state['revision'])
    catalog.publish(state, draft['id'], expected_revision=state['revision'])
    return catalog.open_run(state, draft['id'], 1, expected_revision=state['revision'])


def ask(state, run, index, answers, reveal=True):
    catalog.open_question(state, run['id'], run['snapshot']['questions'][index]['id'],
                          expected_revision=state['revision'], duration=None)
    delivery = state['runs'][-1]['delivery']['id']
    for principal, choice in answers.items():
        catalog.submit_answer(state, run['id'], delivery, principal, choice)
    catalog.close_question(state, run['id'], expected_revision=state['revision'])
    if reveal:
        catalog.reveal_question(state, run['id'], expected_revision=state['revision'])


NAMES = {'ada': 'Ada Lovelace', 'ben': 'Ben', 'cy': 'Cy Young', 'gone': None}


class Standings(unittest.TestCase):
    def test_revealed_points_rank_with_shared_places_and_no_guests(self):
        state = catalog.empty()
        run = quiz(state)
        ask(state, run, 0, {'ada': 0, 'ben': 0, 'cy': 1, 'guest:x': 0, 'gone': 0})
        ask(state, run, 1, {'ada': 1, 'ben': 1, 'cy': 0}, reveal=False)
        rows = catalog.standings(state, NAMES.get)
        self.assertEqual([(r['name'], r['earned'], r['rank']) for r in rows],
                         [('Ada Lovelace', 1, 1), ('Ben', 1, 1), ('Cy Young', 0, 3)])
        self.assertEqual({r['available'] for r in rows}, {1})
        catalog.reveal_question(state, run['id'], expected_revision=state['revision'])
        rows = catalog.standings(state, NAMES.get)
        self.assertEqual([(r['name'], r['earned'], r['rank']) for r in rows],
                         [('Cy Young', 2, 1), ('Ada Lovelace', 1, 2), ('Ben', 1, 2)])
        self.assertEqual(catalog.masked('Ada Lovelace'), 'Ada L.')
        self.assertEqual(catalog.masked('Ben'), 'Ben')
        self.assertEqual(catalog.masked('  '), 'Participant')

    def test_the_hall_shows_the_top_five_masked_and_a_champion_only_when_settled(self):
        state = catalog.empty()
        run = quiz(state)
        with self.assertRaisesRegex(catalog.Conflict, 'Reveal a scored quiz answer'):
            catalog.share_leaderboard(state, 'standings', [], expected_revision=state['revision'])
        ask(state, run, 0, {'ada': 0, 'ben': 1})
        catalog.open_question(state, run['id'], run['snapshot']['questions'][1]['id'],
                              expected_revision=state['revision'], duration=None)
        rows = catalog.standings(state, NAMES.get)
        with self.assertRaisesRegex(catalog.Conflict, 'Close open quiz questions'):
            catalog.share_leaderboard(state, 'champion', rows, expected_revision=state['revision'])
        board = catalog.share_leaderboard(state, 'standings', rows, expected_revision=state['revision'])
        self.assertEqual(board['rows'][0], {'rank': 1, 'earned': 1, 'name': 'Ada L.'})
        # A shared question takes the hall back from the board.
        self.assertEqual(catalog.hall_view(state)['kind'], 'standings')
        catalog.share_hall(state, run['id'], True, expected_revision=state['revision'])
        self.assertIsNone(state['board'])
        catalog.close_question(state, run['id'], expected_revision=state['revision'])
        with self.assertRaisesRegex(catalog.Conflict, 'Reveal or finish'):
            catalog.share_leaderboard(state, 'champion', rows, expected_revision=state['revision'])
        catalog.reveal_question(state, run['id'], expected_revision=state['revision'])
        champion = catalog.share_leaderboard(state, 'champion', catalog.standings(state, NAMES.get), prize=' A book ',
                                             expected_revision=state['revision'])
        self.assertEqual((champion['tied'], champion['prize']), (False, 'A book'))
        self.assertNotIn('principal', str(champion))
        self.assertIsNone(catalog.share_leaderboard(state, 'off', [], expected_revision=state['revision']))
        with self.assertRaises(ValueError):
            catalog.share_leaderboard(state, 'standings', rows, prize='x', expected_revision=state['revision'])


class LeaderboardHTTP(unittest.TestCase):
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

    def test_participants_are_named_from_the_roster_and_the_hall_gets_first_names(self):
        [row] = event_config.list_roster(self.service)
        row['members'][1]['name'] = 'Bea Second Person'
        event_config.save_roster(self.service, [row])
        first = self.fixture.login(self.fixture.issue('participant', pair=1, member=1))
        second = self.fixture.login(self.fixture.issue('participant', pair=1, member=2))
        guest = self.fixture.login(workspace.S.CFG['guest_password'])
        names = {1: 'Live Test Person', 2: 'Bea Second Person'}
        draft = self.execute('save', {'title': 'Quiz', 'kind': 'quiz', 'audiences': ['participant', 'guest'], 'questions': [
            {'type': 'single', 'prompt': 'Q?', 'options': ['A', 'B'], 'correct': [0], 'points': 3}]})
        self.execute('publish', {'activity_id': draft['id']})
        run = self.execute('open_run', {'activity_id': draft['id'], 'version': 1})
        self.execute('open_question', {'run_id': run['id'], 'question_id': run['snapshot']['questions'][0]['id']})
        delivery = self.fixture.get('/api/participant/engagement', cookie=first)[0]['question']['delivery']['id']
        for cookie, choice in ((first, 1), (second, 0), (guest, 0)):
            path = '/api/engagement/player' if cookie is guest else '/api/participant/engagement'
            self.fixture.post(path, {'run_id': run['id'], 'delivery_id': delivery, 'choice': choice}, cookie=cookie)
        self.execute('close_question', {'run_id': run['id']})
        desk = self.fixture.get('/api/desk/engagement', cookie=self.fixture.admin)[0]
        self.assertEqual([row['earned'] for row in desk['leaderboard']], [0, 0])
        self.execute('reveal_question', {'run_id': run['id']})
        desk = self.fixture.get('/api/desk/engagement', cookie=self.fixture.admin)[0]
        self.assertEqual([(row['rank'], row['name'], row['earned']) for row in desk['leaderboard']],
                         [(1, names[2], 3), (2, names[1], 0)])
        # The team shows only when the event uses teams.
        self.assertEqual(desk['leaderboard'][0]['label'], 'Bea Second Person · Team 1')
        self.assertNotIn('players', desk)
        board = self.execute('share_leaderboard', {'show': 'champion'})
        self.assertEqual(board['rows'][0]['name'], catalog.masked(names[2]))
        public = self.fixture.get('/api/public', cookie=guest)[0]
        self.assertEqual(public['quiz']['kind'], 'champion')
        self.assertEqual(public['quiz']['rows'][0]['name'], catalog.masked(names[2]))
        # With Quiz off the board leaves the hall, and it can still be hidden.
        record = event_record.get(self.service)
        event_record.save(self.service, {'modules': {'quiz': False, 'engagement': True}}, record['revision'], 'test')
        self.assertIsNone(catalog.hall_quiz(self.service))
        with self.assertRaisesRegex(catalog.Conflict, 'Quiz is turned off'):
            self.execute('share_leaderboard', {'show': 'standings'})
        self.execute('share_leaderboard', {'show': 'off'})


if __name__ == '__main__':
    unittest.main()
