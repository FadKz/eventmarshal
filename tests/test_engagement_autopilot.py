"""Plans and Autopilot: the server sends the questions without a browser awake."""
import unittest
from copy import deepcopy
from unittest.mock import patch

import engagement_catalog as catalog
import event_record


class AutopilotTest(unittest.TestCase):
    def setUp(self):
        self.now = 1000.0
        clock = patch.object(catalog.time, 'time', side_effect=lambda: self.now)
        clock.start(); self.addCleanup(clock.stop)
        self.state = catalog.empty()

    def do(self, action, **payload):
        if action in ('skip_question', 'close_question', 'pause_question', 'extend_question') and 'step' not in payload:
            catalog._tick(self.state)
            payload['step'] = catalog.step_of(catalog._find_run(self.state, payload['run_id']))
        catalog._validate_command(action, payload)
        return catalog._apply(self.state, action, payload, self.state['revision'])

    def run_of(self, count=3, title='Quiz', plan=None, seconds=(None, 40)):
        questions = [{'type': 'single', 'prompt': f'Q{i}', 'options': ['A', 'B'], 'correct': [0],
                      **({'seconds': seconds[i]} if i < len(seconds) and seconds[i] else {})} for i in range(count)]
        draft = self.do('save', title=title, kind='quiz', questions=questions,
                        plan=plan or {'mode': 'autopilot', 'seconds': 20, 'reveal': True, 'pause': 10})
        self.do('publish', activity_id=draft['id'])
        return self.do('open_run', activity_id=draft['id'], version=1)['id']

    def at(self, moment, run_id):
        self.now = moment
        catalog._tick(self.state)
        run = catalog._find_run(self.state, run_id)
        delivery = run.get('delivery') or {}
        return len(run.get('delivered_question_ids', [])), catalog._delivery_status(delivery) if delivery else None

    def test_round_runs_by_itself_with_planned_times(self):
        run_id = self.run_of()
        self.do('start_autopilot', run_id=run_id, hall=True)
        self.assertEqual(self.at(1001, run_id), (0, None))
        self.assertFalse(catalog._find_run(self.state, run_id).get('hall_shared'))
        self.assertEqual(self.at(1003, run_id), (1, 'open'))
        self.assertTrue(catalog._find_run(self.state, run_id)['hall_shared'])
        self.assertEqual(self.at(1023, run_id), (1, 'revealed'))
        self.assertEqual(self.at(1033, run_id), (2, 'open'))
        self.assertEqual(self.at(1072, run_id), (2, 'open'))  # its own 40 seconds
        self.assertEqual(self.at(1073, run_id), (2, 'revealed'))
        self.assertEqual(self.at(1083, run_id), (3, 'open'))
        self.assertEqual(self.at(1103, run_id), (3, 'revealed'))
        self.do('finish_run', run_id=run_id)

    def test_late_reader_sees_the_same_deliveries(self):
        run_id = self.run_of()
        self.do('start_autopilot', run_id=run_id)
        late = deepcopy(self.state)
        for moment in (1003, 1010, 1040, 1090):
            self.at(moment, run_id)
        catalog._tick(late, 1090)
        ids = lambda state: [d['id'] for d in [*state['runs'][0]['deliveries'], state['runs'][0]['delivery']]]
        self.assertEqual(ids(self.state), ids(late))
        self.assertEqual([d['status'] for d in late['runs'][0]['deliveries']], ['revealed', 'revealed'])

    def test_answers_count_only_for_the_open_question(self):
        run_id = self.run_of()
        self.do('start_autopilot', run_id=run_id)
        self.at(1005, run_id)
        first = self.state['runs'][0]['delivery']['id']
        catalog.submit_answer(self.state, run_id, first, 'p1', 0)
        self.at(1040, run_id)
        with self.assertRaises(catalog.Conflict):
            catalog.submit_answer(self.state, run_id, first, 'p2', 0)
        catalog.submit_answer(self.state, run_id, self.state['runs'][0]['delivery']['id'], 'p2', 0)

    def test_pause_moves_the_rest_of_the_round(self):
        run_id = self.run_of()
        self.do('start_autopilot', run_id=run_id)
        self.at(1013, run_id)
        self.do('pause_question', run_id=run_id)
        self.assertEqual(self.at(1500, run_id), (1, 'paused'))
        self.do('resume_question', run_id=run_id)
        self.assertEqual(self.at(1509, run_id), (1, 'open'))
        self.assertEqual(self.at(1519, run_id), (1, 'revealed'))
        self.do('pause_question', run_id=run_id)  # between two questions
        self.assertEqual(self.at(1600, run_id), (1, 'revealed'))
        self.do('resume_question', run_id=run_id)
        self.assertEqual(self.at(1600.5, run_id), (1, 'revealed'))
        self.assertEqual(self.at(1601.5, run_id), (2, 'open'))

    def test_skip_extend_and_take_over(self):
        run_id = self.run_of()
        self.do('start_autopilot', run_id=run_id)
        self.at(1005, run_id)
        self.do('extend_question', run_id=run_id, seconds=15)
        self.assertEqual(self.at(1037, run_id), (1, 'open'))
        self.assertEqual(self.at(1047, run_id), (1, 'revealed'))
        self.do('skip_question', run_id=run_id)  # straight to the next question
        self.assertEqual(self.at(1047, run_id), (2, 'open'))
        self.now = 1050
        self.do('skip_question', run_id=run_id)  # end this one early, show its answer
        self.assertEqual(self.at(1050, run_id), (2, 'revealed'))
        self.assertEqual(self.at(1060.1, run_id), (3, 'open'))
        other = self.run_of(title='Other')
        self.do('close_question', run_id=run_id)
        self.do('start_autopilot', run_id=other)
        self.at(1064, other)
        self.do('stop_autopilot', run_id=other)
        self.assertEqual(self.at(2000, other), (1, 'revealed'))
        run = catalog._find_run(self.state, other)
        self.do('open_question', run_id=other, question_id=run['snapshot']['questions'][1]['id'])

    def test_closing_by_hand_takes_over(self):
        run_id = self.run_of()
        self.do('start_autopilot', run_id=run_id)
        self.at(1005, run_id)
        self.do('close_question', run_id=run_id)
        self.assertEqual(self.at(3000, run_id), (1, 'closed'))

    def test_scheduled_start_and_other_questions(self):
        run_id = self.run_of()
        with self.assertRaises(ValueError):
            self.do('start_autopilot', run_id=run_id, at=999)
        self.do('start_autopilot', run_id=run_id, at=1600)
        other = self.run_of(title='Other', plan={'mode': 'manual'})
        first, second = (q['id'] for q in catalog._find_run(self.state, other)['snapshot']['questions'][:2])
        with self.assertRaises(catalog.Conflict):
            self.do('open_question', run_id=other, question_id=first, duration=None)
        self.do('open_question', run_id=other, question_id=first, duration=30)
        with self.assertRaises(catalog.Conflict):
            self.do('extend_question', run_id=other, seconds=600)
        self.at(1031, other)
        with self.assertRaises(catalog.Conflict):
            self.do('start_autopilot', run_id=other, at=1650)
        self.assertEqual(self.at(1601, run_id), (1, 'open'))
        self.assertIsNotNone(second)

    def test_a_control_meant_for_an_earlier_question_is_refused(self):
        run_id = self.run_of()
        self.do('start_autopilot', run_id=run_id, at=1100)
        self.at(1101, run_id)
        run = catalog._find_run(self.state, run_id)
        with self.assertRaises(catalog.Conflict):  # "Start now", pressed just as it started
            self.do('skip_question', run_id=run_id, step='none')
        first = catalog.step_of(run)
        self.at(1131, run_id)
        for action, extra in (('skip_question', {}), ('close_question', {}), ('pause_question', {}), ('extend_question', {'seconds': 15})):
            with self.assertRaises(catalog.Conflict):
                self.do(action, run_id=run_id, step=first, **extra)
            with self.assertRaises(ValueError):
                self.do(action, run_id=run_id, step=None, **extra)
        self.assertEqual(self.at(1131, run_id), (2, 'open'))

    def test_two_rounds_never_overlap(self):
        first, second = self.run_of(), self.run_of(title='Second')
        self.do('start_autopilot', run_id=first)  # 1003 to 1103
        self.do('start_autopilot', run_id=second, at=1110)
        self.at(1005, first)
        before = deepcopy(self.state)
        for action, run_id, extra in (('skip_question', second, {}), ('extend_question', first, {'seconds': 60})):
            with self.assertRaises(catalog.Conflict):
                self.do(action, run_id=run_id, **extra)
        self.assertEqual(self.state, before)
        self.do('pause_question', run_id=first)
        self.now = 1050
        before = deepcopy(self.state)
        with self.assertRaises(catalog.Conflict):
            self.do('resume_question', run_id=first)
        self.assertEqual(self.state, before)
        self.do('stop_autopilot', run_id=second)
        self.do('resume_question', run_id=first)
        self.assertEqual(self.at(1051, first), (1, 'open'))

    def test_the_latest_round_has_the_hall_for_a_late_reader(self):
        later, sooner = self.run_of(count=1), self.run_of(count=1, title='Sooner')
        self.do('start_autopilot', run_id=later, at=2000, hall=True)
        self.do('start_autopilot', run_id=sooner, at=1500, hall=True)
        self.at(2001, later)
        self.assertTrue(catalog._find_run(self.state, later).get('hall_shared'))
        self.assertFalse(catalog._find_run(self.state, sooner)['hall_shared'])

    def test_modules_stay_locked_between_questions(self):
        run_id = self.run_of()
        self.do('start_autopilot', run_id=run_id)
        self.at(1025, run_id)
        kv = {'engagement_catalog_v1': self.state}.get
        with patch.object(event_record.time, 'time', side_effect=lambda: self.now):
            self.assertTrue(event_record._hub_live(kv, ('quiz',)))
            self.do('stop_autopilot', run_id=run_id)
            self.assertFalse(event_record._hub_live(kv, ('quiz',)))

    def test_plan_is_checked_kept_and_private(self):
        for plan in ({'mode': 'auto'}, {'mode': 'autopilot', 'seconds': None}, {'pause': 1}, {'seconds': 2}, {'x': 1}):
            with self.assertRaises(ValueError):
                self.run_of(plan=plan)
        run_id = self.run_of()
        draft = self.state['activities'][0]['draft']
        kept = self.do('save', id=draft['id'], title='Renamed', kind='quiz', questions=draft['questions'])
        self.assertEqual(kept['plan']['mode'], 'autopilot')
        self.do('start_autopilot', run_id=run_id)
        self.at(1005, run_id)
        view = catalog.player_view(self.state['runs'][0])
        self.assertNotIn('plan', view)
        self.assertNotIn('autopilot', view)
        self.assertNotIn('seconds', view['questions'][0])
        with self.assertRaises(ValueError):
            self.do('save', title='S', kind='survey', questions=[{'type': 'rating', 'prompt': 'R'}], plan={})


if __name__ == '__main__':
    unittest.main()
