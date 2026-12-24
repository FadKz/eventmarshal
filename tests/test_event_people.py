"""People first: teams are optional and walk-ins need no free team slot while Judging is off."""
import event_config
import event_operations
import event_people
import test_event_day_rehearsal as day

S = day.S


class EventPeople(day.EventDayRehearsal):
    def general(self, people=3):
        revision = self.read('event.record')['event']['revision']
        self.execute('event.update', revision=revision, type='general', starter_agenda=True)
        self.execute('event.configure', participant_count=people, team_size=1, judge_count=0)

    def desk(self, body=None, expected=200):
        if body is not None:
            body = dict(body, revision=self.desk()['revision'])
        return self.browser('/api/registration', body, cookie=self.admin, expected=expected)

    def fill(self, names):
        rows = [{'pair': i, 'partner': '', 'members': [{'id': 1, 'name': name, 'coach': False}]}
                for i, name in enumerate(names, 1)]
        self.execute('roster.replace', rows=rows)

    def test_a_general_event_lists_people_without_teams(self):
        self.general()
        self.fill(['Ada Example', 'Ben Example'])
        state = self.desk()
        self.assertEqual(state['people']['grouped'], False)
        self.assertEqual(state['people']['growable'], True)
        people = event_people.people(S)
        self.assertEqual([(p['name'], p['group']) for p in people], [('Ada Example', None), ('Ben Example', None)])
        self.assertEqual(event_people.label(S, 1, 'Ada Example'), 'Ada Example')
        # The help desk speaks about people, and has no judging topic.
        topics = event_operations.categories(S)
        self.assertNotIn('judging', topics)
        self.assertEqual(topics['arrival'], 'Registration or check-in')

    def test_walk_ins_take_the_next_place_and_then_grow_the_event(self):
        self.general(people=2)
        self.fill(['Ada Example'])
        first = self.desk({'action': 'walk_in', 'name': 'Cy Walkin', 'company': 'Acme', 'checked_in': True})
        self.assertEqual((first['pair'], first['member']), (2, 1))
        self.assertEqual(event_config.config(S)['participant_count'], 2)
        # Every place is taken: a new one is added for the next arrival.
        second = self.desk({'action': 'walk_in', 'name': 'Di Walkin', 'checked_in': True})
        self.assertEqual((second['pair'], second['member']), (3, 1))
        self.assertEqual(event_config.config(S)['participant_count'], 3)
        team = next(t for t in second['state']['teams'] if t['pair'] == 3)
        self.assertEqual(team['members'][0]['name'], 'Di Walkin')
        self.assertTrue(team['members'][0]['checked_in'])
        checkins = {item['name']: item['checked_in'] for item in self.read('attendees.checkins', category='participant')['attendees']}
        self.assertEqual(checkins, {'Ada Example': False, 'Cy Walkin': True, 'Di Walkin': True})
        refused = self.desk({'action': 'walk_in', 'name': '  '}, expected=400)
        self.assertIn('participant name', refused['error'])

    def test_with_judging_on_capacity_stays_with_admin(self):
        self.execute('event.configure', participant_count=2, team_size=2, judge_count=1)
        self.execute('roster.replace', rows=[{'pair': 1, 'partner': 'Synthetic Company', 'members': [
            {'id': 1, 'name': 'Ada Example', 'coach': False}, {'id': 2, 'name': 'Ben Example', 'coach': False}]}])
        state = self.desk()
        self.assertEqual((state['people']['grouped'], state['people']['growable']), (True, False))
        refused = self.desk({'action': 'walk_in', 'name': 'Cy Walkin'}, expected=409)
        self.assertIn('Ask Admin', refused['error'])
        self.assertEqual(event_config.config(S)['participant_count'], 2)
        self.browser('/api/desk/roster', {'rows': [], 'grow_to': 3}, cookie=self.admin, expected=400)
        self.assertEqual(event_people.label(S, 1, 'Ada Example'), 'Ada Example · Team 1')

    def test_admin_adds_places_when_saving_the_people_list(self):
        self.general(people=1)
        rows = [{'pair': i, 'partner': 'Acme' if i == 2 else '', 'members': [{'id': 1, 'name': 'Person %d' % i, 'coach': 0}]}
                for i in range(1, 4)]
        saved = self.browser('/api/desk/roster', {'rows': rows, 'grow_to': 3}, cookie=self.admin)
        self.assertEqual(saved['rows'], 3)
        listed = self.browser('/api/desk/roster', cookie=self.admin)
        self.assertEqual(listed['people']['capacity'], 3)
        self.assertEqual([p['organisation'] for p in event_people.people(S)], ['', 'Acme', ''])
        # Shrinking through this route is refused: it would drop people.
        self.browser('/api/desk/roster', {'rows': rows, 'grow_to': 2}, cookie=self.admin, expected=400)

    def test_teams_of_several_people_still_group_without_judging(self):
        self.general(people=4)
        self.execute('event.configure', participant_count=4, team_size=2, judge_count=0)
        self.assertTrue(self.desk()['people']['grouped'])
        self.assertEqual(event_people.label(S, 2, 'Ada Example'), 'Ada Example · Team 2')

    def test_agents_list_people_and_register_walk_ins(self):
        self.general(people=1)
        self.fill(['Ada Example'])
        body = self.f.prepared('people.walk_in', {'name': 'Ben Walkin', 'checked_in': True})
        code, result = self.f.req('execute', body)
        self.assertEqual(code, 200, result)
        placed = result['data']
        self.assertEqual((placed['pair'], placed['member']), (2, 1))
        listed = self.read('people.list')
        self.assertEqual([p['name'] for p in listed['people']], ['Ada Example', 'Ben Walkin'])
        self.assertFalse(listed['settings']['grouped'])

    def test_growing_keeps_clocks_and_is_undone_when_the_save_fails(self):
        self.general(people=1)
        self.fill(['Ada Example'])
        S.kv_set('clock', dict(S.kv_get('clock') or {}, marker='kept'))
        before = len(S.DB.execute("SELECT 1 FROM audit WHERE action='event-configuration'").fetchall())
        self.desk({'action': 'walk_in', 'name': 'Ben Walkin'})
        self.assertEqual(S.kv_get('clock').get('marker'), 'kept')
        self.assertEqual(len(S.DB.execute("SELECT 1 FROM audit WHERE action='event-configuration'").fetchall()), before + 1)
        # A bad check-in value is refused before any place is added.
        self.desk({'action': 'walk_in', 'name': 'Cy Walkin', 'checked_in': 'yes'}, expected=400)
        self.assertEqual(event_config.config(S)['participant_count'], 2)
        # An Admin save that fails takes back the places it added.
        bad = [{'pair': 1, 'partner': '', 'members': [{'id': 1, 'name': 'x' * 81, 'coach': 0}]}]
        self.browser('/api/desk/roster', {'rows': bad, 'grow_to': 5}, cookie=self.admin, expected=400)
        self.assertEqual(event_config.config(S)['participant_count'], 2)

    def test_a_stale_people_list_cannot_erase_a_walk_in(self):
        self.general(people=2)
        self.fill(['Ada Example'])
        listed = self.browser('/api/desk/roster', cookie=self.admin)
        self.desk({'action': 'walk_in', 'name': 'Ben Walkin'})
        rows = [{'pair': 1, 'partner': '', 'members': [{'id': 1, 'name': 'Ada Example', 'coach': 0}]},
                {'pair': 2, 'partner': '', 'members': [{'id': 1, 'name': '', 'coach': 0}]}]
        self.browser('/api/desk/roster', {'rows': rows, 'revision': listed['revision']}, cookie=self.admin, expected=409)
        self.assertEqual([p['name'] for p in event_people.people(S)], ['Ada Example', 'Ben Walkin'])

    def test_a_help_retry_replays_after_judging_is_turned_off(self):
        self.assertIn('judging', event_operations.categories(S))
        self.general()
        self.assertIn('judging', event_operations.categories(S, selectable=False))


if __name__ == '__main__':
    import unittest
    unittest.main()
