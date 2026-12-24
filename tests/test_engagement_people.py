"""People without a team use the Engagement Hub like anyone else: a walk-in at
a general event answers quiz questions and surveys and asks audience questions,
and no hub screen names a team."""
import json
from unittest.mock import patch

import engagement_catalog as catalog
import test_event_people as people

S = people.S
ORGANIZER = {'role': 'organizer', 'credential_id': 'organizer'}


class EngagementWithoutTeams(people.EventPeople):
    # Only this file's test runs here, not the inherited event-day scenarios.
    locals().update({name: None for name in dir(people.EventPeople) if name.startswith('test_')})

    def setUp(self):
        super().setUp()
        flag = patch.dict('os.environ', {'EVENTMARSHAL_ENGAGEMENT_V2': '1'})
        flag.start(); self.addCleanup(flag.stop)
        self.request = iter(range(1, 10**6))

    def control(self, action, payload):
        state = S.kv_get(catalog.KEY) or catalog.empty()
        return catalog.execute(S, action, payload, expected_revision=state['revision'],
                               request_id='%032x' % next(self.request), identity=ORGANIZER)

    def test_a_walk_in_without_a_team_takes_part(self):
        self.general(people=1)
        revision = self.read('event.record')['event']['revision']
        self.execute('event.update', revision=revision, modules={'quiz': True, 'engagement': True})
        self.fill(['Ada Example'])
        placed = self.desk({'action': 'walk_in', 'name': 'Cy Walkin', 'checked_in': True})
        self.assertEqual((placed['pair'], placed['member']), (2, 1))
        phone = self.account('participant', pair=2, member=1)

        draft = self.control('save', {'title': 'Warm-up', 'kind': 'quiz', 'questions': [
            {'type': 'single', 'prompt': 'Which room?', 'options': ['Hall', 'Lab'], 'correct': [0]}]})
        self.control('publish', {'activity_id': draft['id']})
        run = self.control('open_run', {'activity_id': draft['id'], 'version': 1})
        self.control('open_question', {'run_id': run['id'], 'question_id': run['snapshot']['questions'][0]['id']})
        view = self.browser('/api/participant/engagement', cookie=phone)
        question = view['question']
        self.assertEqual(question['questions'][0]['prompt'], 'Which room?')
        self.browser('/api/participant/engagement', {'run_id': run['id'], 'delivery_id': question['delivery']['id'],
                                                      'choice': 0}, cookie=phone)
        self.control('close_question', {'run_id': run['id']})
        self.control('finish_run', {'run_id': run['id']})

        survey = self.control('save', {'title': 'Feedback', 'kind': 'survey', 'questions': [
            {'type': 'rating', 'prompt': 'Rate the day', 'required': True}]})
        self.control('publish', {'activity_id': survey['id']})
        opened = self.control('open_run', {'activity_id': survey['id'], 'version': 1, 'minutes': 30})
        [offered] = self.browser('/api/participant/engagement', cookie=phone)['surveys']
        self.assertEqual(offered['closes_at'], opened['closes_at'])
        self.browser('/api/participant/engagement', {'run_id': opened['id'],
                                                      'answers': {offered['questions'][0]['id']: 5}}, cookie=phone)

        self.control('configure_questions', {'participants': True, 'guests': False})
        self.browser('/api/engagement/questions', {'text': 'Where is lunch?', 'request_id': 'a' * 32}, cookie=phone)
        desk = self.browser('/api/desk/engagement', cookie=self.admin)
        self.assertEqual(desk['qa'][0]['text'], 'Where is lunch?')
        self.assertEqual(desk['runs'][1]['respondents'], 1)
        self.assertEqual(desk['runs'][0]['question_analytics'][0]['respondents'], 1)
        # Only the quiz leaderboard names people, and without a team.
        board = desk.pop('leaderboard')
        self.assertEqual([(row['name'], row['label']) for row in board], [('Cy Walkin', 'Cy Walkin')])
        self.assertNotIn('Team 2', json.dumps(desk))
        self.assertNotIn('Cy Walkin', json.dumps(desk))
