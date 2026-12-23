"""The event record and its three module switches: Judging, Quiz and Audience engagement."""
import json
import types
import unittest

import event_config
import event_record
import test_event_day_rehearsal as day

S = day.S
access = day.machine.access


class EventRecord(day.EventDayRehearsal):
    def admin_event(self, body=None, expected=200):
        return self.browser('/api/admin/event', body, cookie=self.admin, expected=expected)

    def update(self, expected=200, **fields):
        fields.setdefault('revision', self.read('event.record')['event']['revision'])
        return self.execute('event.update', expected=expected, **fields)

    def test_existing_installs_read_as_a_pitch_competition_with_every_module_on(self):
        record = self.admin_event()
        self.assertFalse(record['event']['saved'])
        self.assertEqual(record['event']['type'], 'pitch_competition')
        self.assertEqual(record['event']['modules'], {'judging': True, 'quiz': True, 'engagement': True})
        self.assertEqual(record['event']['name'], S.CONTENT['event']['name'])
        self.assertEqual({t['id'] for t in record['templates']}, {'pitch_competition', 'general'})
        self.assertEqual(self.public()['modules'], record['event']['modules'])

    def test_admin_saves_basics_and_a_stale_form_is_refused(self):
        saved = self.admin_event({'revision': 0, 'name': 'Spring  Workshop', 'venue': 'Hall B',
                                  'start_date': '2027-03-14', 'end_date': '2027-03-15', 'timezone': 'UTC'})
        self.assertEqual(saved['event']['revision'], 1)
        self.assertEqual(saved['event']['name'], 'Spring Workshop')
        self.assertEqual(self.public()['event'], 'Spring Workshop')
        info = self.browser('/api/info', headers=self.viewer)
        self.assertEqual((info['event'], info['date'], info['venue']), ('Spring Workshop', '14 to 15 March 2027', 'Hall B'))
        stale = self.admin_event({'revision': 0, 'name': 'Other'}, expected=409)
        self.assertEqual(stale['code'], 'event_changed')
        bad = self.admin_event({'revision': 1, 'start_date': '2027-03-16', 'end_date': '2027-03-15'}, expected=400)
        self.assertIn('on or after', bad['error'])
        self.admin_event({'revision': 1, 'timezone': 'Not a zone!'}, expected=400)

    def test_general_event_turns_judging_off_and_starts_from_its_agenda(self):
        # The sample agenda has pitch and Final scenes, so Judging cannot go off without fixing them.
        refused = self.update(expected=400, type='general')
        self.assertIn('need another scene', refused['error']['message'])
        result = self.update(type='general', starter_agenda=True)
        self.assertEqual(result['event']['modules'], {'judging': False, 'quiz': False, 'engagement': True})
        scenes = {item['scene'] for item in self.read('schedule.items')['items']}
        self.assertFalse(scenes & set(event_record.JUDGING_SCENES))
        self.assertEqual(self.read('schedule.items')['items'][0]['title'], 'Arrival and registration')
        view = self.public()
        self.assertEqual((view['rows'], view['stations'], view['reveal']), ([], [], 'hidden'))
        # A judging scene forced on the screen falls back to information.
        S.kv_set('program', dict(S.program_now(), scene='pitch'))
        self.assertEqual(self.public()['scene'], 'info')
        self.assertEqual(self.read('operations.readiness')['facts']['missing_judge_count'], 0)

    def test_modules_that_are_off_refuse_routes_commands_and_dashboards(self):
        self.update(type='general', starter_agenda=True)
        self.assertEqual(self.browser('/api/desk/quiz', cookie=self.admin, expected=404)['code'], 'module_off')
        self.assertEqual(self.browser('/api/desk/scores', cookie=self.admin, expected=404)['module'], 'judging')
        code, result = self.f.req('read', {'resource': 'final.state', 'arguments': {}})
        self.assertEqual((code, result['error']['code']), (409, 'module_off'))
        code, result = self.f.req('read', {'resource': 'quiz.state', 'arguments': {}})
        self.assertEqual((code, result['error']['code']), (409, 'module_off'))
        self.assertEqual(self.read('audience.state')['packs'] is not None, True)
        code, page, _ = access.request('GET', '/judge/1', cookie=self.admin)
        self.assertEqual(code, 404)
        # Agenda edits cannot bring a judging scene back while Judging is off.
        items = self.read('schedule.items')['items']
        items[1] = dict(items[1], scene='pitch')
        result = self.execute('schedule.replace', expected=400, items=items, note='try pitch')
        self.assertIn('needs another scene', result['error']['message'])
        # Turning a module back on brings its routes back.
        self.update(modules={'quiz': True})
        self.browser('/api/desk/quiz', cookie=self.admin)

    def test_judging_stays_on_while_live_has_scores(self):
        live = S.WORKSPACE.live
        with live:
            live.execute("INSERT INTO sheets(kind,pair,station,round,judge,ticks,ai,spoke,notes,feedback,asked,raised,created,app_version,content_version) "
                         "VALUES('round',1,1,1,'J','[]',0,0,'','','[]','[]',1,'t','1')")
        result = self.update(expected=409, type='general', starter_agenda=True)
        self.assertEqual(result['error']['code'], 'module_locked')
        self.assertTrue(self.read('event.record')['modules'][0]['locked'])

    def test_zero_judges_only_while_judging_is_off(self):
        with self.assertRaises(ValueError):
            event_config.validate_for(S, {'participant_count': 6, 'team_size': 2, 'judge_count': 0})
        self.update(type='general', starter_agenda=True)
        self.execute('event.configure', participant_count=6, team_size=1, judge_count=0)
        self.assertEqual(event_config.config(S)['rounds'], 0)
        refused = self.update(expected=400, modules={'judging': True})
        self.assertIn('at least 1', refused['error']['message'])

    def test_zero_judges_with_more_teams_than_assignment_rows(self):
        self.update(type='general', starter_agenda=True)
        self.execute('event.configure', participant_count=6, team_size=1, judge_count=0)
        self.execute('event.configure', participant_count=900, team_size=1, judge_count=0)
        self.assertEqual(event_config.assignment_for(S, 850)['station'], 0)
        self.assertEqual(event_config.assignment_for(S, 850, read_only=True)['round'], 0)
        self.execute('roster.replace', rows=[{'pair': 850, 'partner': '', 'members': [
            {'id': 1, 'name': 'Synthetic Attendee', 'coach': False}]}])
        participant = self.account('participant', pair=850, member=1)
        self.assertTrue(participant)
        preview = self.browser('/api/admin/configuration/preview', {'participant_count': 10, 'team_size': 1,
                               'judge_count': 0}, cookie=self.admin)
        self.assertIn('plan_digest', preview)

    def test_desk_and_display_controls_hide_judging(self):
        self.update(type='general', starter_agenda=True)
        state = self.browser('/api/desk/state', cookie=self.admin)
        self.assertEqual((state['stations'], state['preliminary']), ([], []))
        status = self.f.status()
        envelope = {'context': status['context'], 'revision': status['revision']}
        code, result = self.f.req('prepare', {'command': 'display.mode', 'arguments': {'mode': 'live'}, **envelope})
        self.assertEqual((code, result['error']['code']), (409, 'module_off'))
        result = self.execute('program.scene', expected=409, scene='final')
        self.assertEqual(result['error']['code'], 'module_off')
        self.assertNotIn('quiz_leaderboard', self.browser('/api/public?presenter=1', headers=self.viewer))

    def test_judge_grants_are_kept_but_not_offered_while_judging_is_off(self):
        self.execute('event.configure', participant_count=6, team_size=2, judge_count=2)
        judge = self.account('judge', station=1)
        me = self.browser('/api/access/me', cookie=judge)
        self.assertIn('judge', [d['role'] for d in me.get('dashboards', [])])
        self.update(type='general', starter_agenda=True)
        me = self.browser('/api/access/me', cookie=judge)
        self.assertNotIn('judge', [d['role'] for d in me.get('dashboards', [])])
        db = S.event_access.auth_db(S)
        self.assertTrue(db.execute("SELECT 1 FROM account_grants WHERE role='judge'").fetchone())
        accounts = self.browser('/api/admin/accounts', cookie=self.admin)
        self.assertNotIn('judge', [r['id'] for r in accounts['roles']])


class Dates(unittest.TestCase):
    def test_date_text(self):
        s = types.SimpleNamespace(CONTENT={'event': {'date': 'Sample date'}})
        def text(start, end=''):
            return event_record.date_text(s, {'start_date': start, 'end_date': end})
        self.assertEqual(text(''), 'Sample date')
        self.assertEqual(text('2027-03-14'), '14 March 2027')
        self.assertEqual(text('2027-03-14', '2027-04-02'), '14 March to 2 April 2027')
        self.assertEqual(text('2027-12-31', '2028-01-01'), '31 December 2027 to 1 January 2028')

    def test_gates(self):
        self.assertEqual(event_record.route_module('/api/desk/quiz/questions.csv'), 'quiz')
        self.assertEqual(event_record.route_module('/api/participant/audience'), 'engagement')
        self.assertIsNone(event_record.route_module('/api/desk/program'))
        self.assertEqual(event_record.command_module('final.start'), 'judging')
        self.assertEqual(event_record.command_module('display.reveal'), 'judging')
        self.assertIsNone(event_record.command_module('display.scene'))
        self.assertEqual(event_record.page_module('/judge/3'), 'judging')


del day
for name in [n for n in dir(EventRecord) if n.startswith('test_') and n not in EventRecord.__dict__]:
    setattr(EventRecord, name, None)

if __name__ == '__main__':
    unittest.main()
