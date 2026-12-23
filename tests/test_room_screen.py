"""Room screen controls: Blank/Holding takeover and cue timers that survive a misstep."""
import unittest
from unittest.mock import patch

import test_event_day_rehearsal as day

S = day.S


class RoomScreen(day.EventDayRehearsal):
    def test_blank_and_holding_sit_above_every_scene_until_resumed(self):
        self.assertEqual(self.public()['screen'], 'live')
        self.assertEqual(self.read('program.state')['screen'], 'live')
        self.execute('program.screen', screen='blank')
        self.assertEqual(self.public()['screen'], 'blank')
        # Changing cue or scene does not lift a blanked screen.
        self.execute('program.select', action='next')
        self.execute('program.scene', scene='message')
        self.assertEqual(self.public()['screen'], 'blank')
        self.execute('program.screen', screen='holding')
        self.assertEqual(self.read('program.state')['screen'], 'holding')
        self.execute('program.screen', screen='live')
        self.assertEqual(self.public()['screen'], 'live')
        code, result = self.f.req('prepare', {'command': 'program.screen', 'arguments': {'screen': 'dark'}})
        self.assertEqual((code, result['error']['code']), (400, 'invalid_arguments'))

    def test_returning_to_the_previous_cue_keeps_its_timer(self):
        items = self.read('schedule.items')['items']
        self.execute('program.select', action='set', id=items[1]['id'])
        started = self.public()['program']['since']
        with patch('time.time', return_value=1800000300):
            self.execute('program.select', action='next')
            self.assertEqual(self.public()['program']['since'], 1800000300)
        with patch('time.time', return_value=1800000310):
            self.execute('program.select', action='previous')
            self.assertEqual(self.public()['program']['since'], started)
            # Reselecting the current cue keeps its timer too.
            self.execute('program.select', action='set', id=items[1]['id'])
            self.assertEqual(self.public()['program']['since'], started)
        with patch('time.time', return_value=1800000400):
            # A cue that was not the one just left starts fresh.
            self.execute('program.select', action='set', id=items[3]['id'])
            self.assertEqual(self.public()['program']['since'], 1800000400)

    def test_screens_receive_round_timing(self):
        timing = self.public()['timing']
        self.assertEqual((timing['pitch_end'], timing['feedback_end'], timing['round'], timing['final']),
                         (S.PITCH_END, S.FEEDBACK_END, S.ROUND_SECONDS, S.FINAL_SECONDS))


# Run only this file's checks, not the inherited event-day scenario.
del day
for name in [n for n in dir(RoomScreen) if n.startswith('test_') and n not in RoomScreen.__dict__]:
    setattr(RoomScreen, name, None)

if __name__ == '__main__':
    unittest.main()
