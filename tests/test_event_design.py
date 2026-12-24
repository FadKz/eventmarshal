"""The room screen design (draft, publish, designer) and the event logo."""
import base64
import json
import os
import struct
import threading
import unittest
from unittest.mock import patch
import zlib

import event_design
import test_event_day_rehearsal as day

S = day.S


def png(width=40, height=20):
    def chunk(kind, data):
        return struct.pack('>I', len(data)) + kind + data + struct.pack('>I', zlib.crc32(kind + data))
    rows = b''.join(b'\0' + b'\xff\x00\x00\xff' * width for _ in range(height))
    return base64.b64encode(b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', width, height, 8, 6, 0, 0, 0))
                            + chunk(b'IDAT', zlib.compress(rows)) + chunk(b'IEND', b'')).decode()


class EventDesign(day.EventDayRehearsal):
    def desk(self, body=None, expected=200, path='/api/desk/design', cookie=None):
        return self.browser(path, body, cookie=cookie or self.admin, expected=expected)

    def admin_logo(self, body=None, expected=200, cookie=None):
        return self.browser('/api/admin/event-logo', body, cookie=cookie or self.admin, expected=expected)

    def screen(self):
        return S.public_state(names=False, presenter=True)

    def test_every_template_is_a_valid_design_and_the_default_needs_no_setup(self):
        for name in event_design.TEMPLATES:
            self.assertEqual(event_design.validate(event_design.from_template(name))['template'], name)
        self.assertEqual(self.screen()['design']['template'], event_design.DEFAULT)
        # Phones never need the design, only the room screen does.
        self.assertNotIn('design', S.public_state(names=False))

    def test_designs_come_light_and_dark_in_every_arrangement(self):
        def light(t):
            return int(t['background'][1:3], 16) > 128
        templates = event_design.TEMPLATES.values()
        self.assertGreaterEqual(sum(map(light, templates)), 9)
        self.assertEqual({t['arrangement'] for t in templates}, set(event_design.ARRANGEMENTS))
        # A design saved before arrangements existed takes its template's.
        old = event_design.from_template('gala')
        del old['arrangement']
        self.assertEqual(event_design.validate(old)['arrangement'], 'centered')

    def test_a_draft_stays_off_the_room_screen_until_published_and_can_be_undone(self):
        state = self.desk()
        item = state['agenda'][1]['id']
        saved = self.desk({'action': 'save', 'revision': state['revision'],
                           'design': {'template': 'gala', 'accent': '#FFAA00', 'sections': {item: {'icon': 'music', 'layout': 'hero'}}}})
        self.assertEqual(saved['draft']['accent'], '#ffaa00')
        self.assertEqual(self.screen()['design']['template'], 'midnight')
        live = self.desk({'action': 'publish', 'revision': saved['revision']})
        self.assertIsNone(live['draft'])
        design = self.screen()['design']
        self.assertEqual((design['template'], design['sections'][1]), ('gala', {'icon': 'music', 'layout': 'hero'}))
        self.assertIsNone(design['sections'][0])
        self.desk({'action': 'restore', 'revision': live['revision']})
        self.assertEqual(self.screen()['design']['template'], 'midnight')

    def test_stale_and_malformed_designs_are_refused(self):
        revision = self.desk()['revision']
        self.desk({'action': 'save', 'revision': revision, 'design': {'template': 'arcade'}})
        self.assertEqual(self.desk({'action': 'publish', 'revision': revision}, expected=409)['code'], 'design_changed')
        for bad in ({'template': 'nope'}, {'accent': 'red'}, {'accent': '#fff;}'}, {'accent': '#ffffff\n'}, {'markup': '<b>'}, {'motion': 1}, {'show': {'clock': 'no'}},
                    {'sections': {'x': {'icon': 'star'}}}, {'sections': {'0' * 32: {'icon': '<svg>'}}}, [], None):
            self.desk({'action': 'save', 'revision': revision + 1, 'design': bad}, expected=400)

    def test_a_damaged_design_never_takes_the_room_screen_down(self):
        event_design._write(S.DB, event_design.KEY, {'revision': 4, 'published': {'template': 'removed-later'}})
        self.assertEqual(self.screen()['design']['template'], event_design.DEFAULT)

    def test_only_organizers_and_admins_can_change_the_design(self):
        self.browser('/api/desk/design', None, headers=self.viewer, expected=401)
        self.browser('/api/desk/design', {'action': 'discard', 'revision': 0}, headers=self.viewer, expected=401)
        self.browser('/api/admin/event-logo', {'revision': 0, 'image': png()}, headers=self.viewer, expected=401)

    def test_an_agent_can_only_leave_a_draft(self):
        state = self.read('display.design')
        result = self.execute('display.design_draft', design={'template': 'festival'}, note='Bright for families.', revision=state['revision'])
        self.assertEqual((result['draft']['template'], result['draft_by'], result['draft_note']), ('festival', 'agent', 'Bright for families.'))
        self.assertEqual(self.screen()['design']['template'], 'midnight')

    def test_logo_upload_serves_the_image_and_marks_every_page(self):
        self.assertIsNone(self.screen()['logo'])
        self.assertNotIn('data-event-logo', self.page('/'))
        saved = self.admin_logo({'revision': 0, 'image': png(), 'plate': 'light'})
        self.assertEqual((saved['logo']['width'], saved['logo']['height'], saved['logo']['plate']), (40, 20, 'light'))
        self.assertEqual(self.screen()['logo'], saved['logo'])
        self.assertIn('data-event-logo="/event-logo?v=1"', self.page('/'))
        code, data, headers = day.machine.access.request('GET', '/event-logo?v=1')
        self.assertEqual((code, data), (200, base64.b64decode(png())))
        self.assertIn('image/png', str(headers))
        self.admin_logo({'revision': 0, 'remove': True}, expected=409)
        self.assertIsNone(self.admin_logo({'revision': 1, 'remove': True})['logo'])
        self.assertEqual(day.machine.access.request('GET', '/event-logo')[0], 404)

    def page(self, path):
        body = day.machine.access.request('GET', path)[1]
        return body.decode() if isinstance(body, bytes) else str(body)

    def test_logo_refuses_everything_but_small_png_and_webp(self):
        svg = base64.b64encode(b'<svg xmlns="http://www.w3.org/2000/svg"><script/></svg>').decode()
        for bad in (svg, 'not base64!', png(4000, 20), png(4, 4), 'A' * 400000, 7, ''):
            self.admin_logo({'revision': 0, 'image': bad}, expected=400)
        self.admin_logo({'revision': 0}, expected=400)

    def test_the_designer_is_off_unless_configured(self):
        with patch.dict(os.environ, {'EVENTMARSHAL_DESIGN_AI_ENABLED': '0'}):
            self.assertFalse(self.desk()['ai'])
            self.assertEqual(self.desk({'prompt': 'gold'}, expected=404, path='/api/desk/design-ai')['code'], 'ai_off')

    def test_the_designer_returns_a_checked_proposal_and_saves_nothing(self):
        answer = {'note': 'Gold for\nthe awards.', 'design': {'template': 'gala', 'accent': '#e9bf6b', 'sections': [
            {'n': 1, 'icon': 'arrival', 'layout': 'agenda'}, {'n': 2, 'icon': 'unicorn', 'layout': 'hero'}, {'n': 9999, 'icon': 'star'}]}}
        seen = []
        def ask(s, system, user):
            seen.append(json.loads(user))
            return '```json\n' + json.dumps(answer) + '\n```'
        with patch.object(event_design, 'ai_ready', return_value=True), patch.object(event_design, '_ask', ask):
            out = self.desk({'prompt': 'gold and formal', 'colours': ['#112233']}, path='/api/desk/design-ai')
            self.assertEqual(out['note'], 'Gold for the awards.')
            agenda = self.desk()['agenda']
            self.assertEqual(out['design']['sections'], {agenda[0]['id']: {'icon': 'arrival', 'layout': 'agenda'},
                                                         agenda[1]['id']: {'icon': 'auto', 'layout': 'hero'}})
            self.assertIsNone(self.desk()['draft'])
            answer['design']['background'] = 'url(x)'
            self.assertIn('unusable', self.desk({'prompt': ''}, path='/api/desk/design-ai', expected=400)['error'])
        # Only event-level facts leave the server: no people, scores or messages.
        self.assertEqual(set(seen[0]), {'request', 'event', 'brand_colours', 'agenda'})
        self.assertEqual(set(seen[0]['agenda'][0]), {'n', 'time', 'title'})

    def test_a_slow_model_holds_nobody_up_and_a_changed_session_gets_no_answer(self):
        wrote = threading.Event()
        def ask(s, system, user):
            def write():
                with S.WORKSPACE.write():
                    wrote.set()
            threading.Thread(target=write, daemon=True).start()
            self.assertTrue(wrote.wait(5), 'an agenda save must not wait for the model')
            if drop:
                S.AUTH_DB.execute('DELETE FROM role_sessions')
                S.AUTH_DB.commit()
            return '{"design": {"template": "gala"}, "note": ""}'
        with patch.object(event_design, 'ai_ready', return_value=True), patch.object(event_design, '_ask', ask):
            drop = False
            self.assertEqual(self.desk({'prompt': ''}, path='/api/desk/design-ai')['design']['template'], 'gala')
            self.assertEqual((S.WORKSPACE.guard.readers, S.WORKSPACE.guard.waiting), (0, 0))
            wrote.clear()
            drop = True
            self.desk({'prompt': ''}, path='/api/desk/design-ai', expected=401)

    def test_an_unprintable_event_name_is_refused(self):
        import event_record
        with self.assertRaises(ValueError):
            event_record.save(S, {'name': 'Broken \ud800 name'}, event_record.get(S)['revision'], 'admin')


# The shared rehearsal scenario already runs in its own module.
for name in [n for n in dir(day.EventDayRehearsal) if n.startswith('test')]:
    setattr(EventDesign, name, None)

if __name__ == '__main__':
    unittest.main()
