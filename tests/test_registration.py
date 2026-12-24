import os
import unittest
import base64
from types import SimpleNamespace
from unittest.mock import patch
from urllib.parse import urlsplit

import registration_desk
import test_workspace_routes as workspace

S = workspace.S
PATH = '/api/registration'
REDEEM = '/api/access/registration-link'


class Registration(unittest.TestCase):
    def setUp(self):
        self.f = workspace.WorkspaceRoutes('test_event_configuration_is_admin_only_and_context_bound')
        self.f.setUp()
        self.addCleanup(self.f.doCleanups)
        self.desk = self.f.login(self.f.issue('registration'))

    def snapshot(self):
        return self.f.get(PATH, cookie=self.desk)[0]

    def command(self, action, status=200, **kwargs):
        return self.f.post(PATH, {'action': action, 'revision': self.snapshot()['revision'], **kwargs},
                           cookie=self.desk, status=status)[0]

    def test_walk_in_and_move_preserves_checkin_but_revokes_old_access(self):
        self.command('register', pair=1, member=2, name='Walk-in Example', checked_in=True)
        issued = self.command('issue', pair=1, member=2)
        old = self.f.login(issued['password'])
        self.command('move', pair=1, member=2, to_pair=2, to_member=1, company='Example Partner')
        self.f.get('/api/participant/state', cookie=old, status=401)
        team = next(row for row in self.snapshot()['teams'] if row['pair'] == 2)
        self.assertTrue(team['members'][0]['checked_in'])
        self.assertEqual(team['members'][0]['name'], 'Walk-in Example')
        self.assertFalse(team['members'][0]['has_password'])

    def arrive(self, status=200, **kwargs):
        return self.f.post(PATH, {'action': 'checkin', 'checked_in': True, **kwargs}, cookie=self.desk, status=status)[0]

    def member(self, pair, member):
        return next(row for row in self.snapshot()['teams'] if row['pair'] == pair)['members'][member-1]

    def test_two_desks_do_not_block_each_other(self):
        name = self.member(1, 1)['name']
        before = self.snapshot()['revision']
        first = self.arrive(pair=1, member=1, name=name)
        self.assertEqual(first['state']['revision'], before, 'an arrival is not a roster change')
        at = self.member(1, 1)['checked_in_at']
        # Repeating a check-in, for example after a lost answer, keeps the first time.
        self.arrive(pair=1, member=1, name=name)
        self.assertEqual(self.member(1, 1)['checked_in_at'], at)
        # An edit prepared before that arrival still goes through.
        self.f.post(PATH, {'action': 'correct', 'revision': before, 'pair': 1, 'member': 1, 'name': 'Corrected Example'},
                    cookie=self.desk)
        # The other desk still shows the old name: it is told, and nothing changes.
        refused = self.arrive(409, pair=1, member=1, name=name)
        self.assertIn('no longer in this place', refused['error'])
        # Without a name the whole list must be up to date, as before.
        self.arrive(409, pair=1, member=1, revision=before)
        self.arrive(409, pair=1, member=1)

    def test_a_team_is_checked_in_together_or_not_at_all(self):
        self.command('register', pair=1, member=2, name='Second Example')
        people = [{'pair': 1, 'member': 1, 'name': self.member(1, 1)['name']}, {'pair': 1, 'member': 2, 'name': 'Second Example'}]
        self.arrive(409, people=[people[0], {**people[1], 'name': 'Someone Else'}])
        self.assertFalse(self.member(1, 1)['checked_in'])
        self.arrive(people=people)
        self.assertTrue(self.member(1, 1)['checked_in'] and self.member(1, 2)['checked_in'])
        for bad in ([], [1], 'x', people * 11, [{'pair': 1, 'member': 1}]):
            self.arrive(400, people=bad)

    def test_the_same_name_is_added_twice_only_on_purpose(self):
        name = self.member(1, 1)['name']
        body = {'action': 'register', 'pair': 2, 'member': 1, 'name': '  ' + name.upper()}
        refused = self.f.post(PATH, body, cookie=self.desk, status=409)[0]
        self.assertIn('already on the list', refused['error'])
        self.f.post(PATH, {**body, 'same_name': 'yes'}, cookie=self.desk, status=400)
        self.f.post(PATH, {**body, 'same_name': True}, cookie=self.desk)
        self.assertEqual(self.member(2, 1)['name'], name.upper())

    def test_desk_sees_when_a_phone_signed_in(self):
        self.assertIsNone(self.member(1, 1)['signed_in_at'])
        qr = self.qr_from('event.example.com', 200, public_url='https://event.example.com')
        before = self.snapshot()['revision']
        self.assertIsNone(self.member(1, 1)['signed_in_at'])
        self.f.post(REDEEM, {'code': urlsplit(qr['link']).fragment})
        self.assertTrue(self.member(1, 1)['signed_in_at'])
        self.assertEqual(self.snapshot()['revision'], before)

    def test_checkin_code_identifies_the_person_until_the_desk_checks_them_in(self):
        issued = self.command('issue', pair=1, member=1)
        guest = self.f.login(issued['password'])
        card = self.f.get('/api/participant/state', cookie=guest)[0]['checkin']
        person = self.member(1, 1)
        self.assertEqual(card['code'], person['code'], 'the desk and the phone agree without storing anything')
        self.assertRegex(card['code'], r'^[0-9A-HJKMNP-TV-Z]{8}$')
        # The drawing holds exactly the squares of the QR code for that text.
        from qrcode import QRCode, constants
        import re
        expected = QRCode(border=0, error_correction=constants.ERROR_CORRECT_M)
        expected.add_data('EM-CHECKIN:' + card['code'])
        expected.make(fit=True)
        drawn = {(int(x) + i, int(y)) for x, y, run in re.findall(r'M(\d+) (\d+)h(\d+)v', card['qr']['path']) for i in range(int(run))}
        self.assertEqual(drawn, {(x, y) for y, row in enumerate(expected.modules) for x, dark in enumerate(row) if dark})
        self.assertEqual(card['qr']['size'], len(expected.modules))
        # It is not a way in.
        self.f.post(REDEEM, {'code': card['code']}, status=403)
        self.f.post('/api/access/login', {'password': card['code']}, status=403)
        self.arrive(pair=1, member=1, name=person['name'])
        self.assertEqual(self.f.get('/api/participant/state', cookie=guest)[0]['checkin'], {'checked_in': True})

    def test_checkin_code_stops_matching_when_the_place_changes_hands(self):
        self.command('register', pair=1, member=2, name='Second Example')
        old = self.member(1, 2)['code']
        codes = [person['code'] for team in self.snapshot()['teams'] for person in team['members'] if person['name']]
        self.assertEqual(len(codes), len(set(codes)))
        self.command('correct', pair=1, member=2, name='Other Example')
        self.assertNotEqual(self.member(1, 2)['code'], old)
        with patch.object(S.event_access, 'active_dataset', return_value='other'):
            self.assertNotEqual(registration_desk.checkin_code(S, 1, 2, 'Second Example'), old)

    def test_only_the_registration_desk_may_ask_for_the_camera(self):
        for path, camera in (('/registration', 'camera=(self)'), ('/home', 'camera=()'), ('/participant', 'camera=()')):
            _, headers = self.f.get(path, cookie=self.desk)
            self.assertIn(camera, headers['permissions-policy'][0], path)

    def qr_from(self, host, status, public_url=None):
        body = {'action': 'qr', 'revision': self.snapshot()['revision'], 'pair': 1, 'member': 1}
        with patch.dict(os.environ):
            os.environ.pop('EVENTMARSHAL_PUBLIC_URL', None)
            if public_url:
                os.environ['EVENTMARSHAL_PUBLIC_URL'] = public_url
            return self.f.post(PATH, body, cookie=self.desk, status=status, headers={'Host': host})[0]

    def test_qr_points_at_the_configured_event_address(self):
        qr = self.qr_from('event.example.com', 200, public_url='https://tickets.example.org/')
        self.assertTrue(qr['link'].startswith('https://tickets.example.org/join#'), qr['link'])

    def test_qr_is_refused_without_an_event_address_instead_of_using_a_placeholder(self):
        refused = self.qr_from('event.example.com', 409)
        self.assertIn('EVENTMARSHAL_PUBLIC_URL', refused['error'])
        self.assertNotIn('link', refused)
        member = next(row for row in self.snapshot()['teams'] if row['pair'] == 1)['members'][0]
        self.assertFalse(member['has_password'], 'a refused QR must not issue access')
        qr = self.qr_from('event.example.com', 200, public_url='https://event.example.com')
        self.assertTrue(qr['link'].startswith('https://event.example.com/join#'), qr['link'])

    def test_join_address_rules(self):
        local, hosted = SimpleNamespace(hosted=lambda: False), SimpleNamespace(hosted=lambda: True)
        with patch.dict(os.environ):
            os.environ.pop('EVENTMARSHAL_PUBLIC_URL', None)
            origin = registration_desk.join_origin
            # The desk on the event laptop itself keeps working as before.
            self.assertEqual(origin(hosted, 'localhost:8080'), 'http://localhost:8080')
            self.assertEqual(origin(local, '127.0.0.1:18155'), 'http://127.0.0.1:18155')
            # Without an https:// event address, no network address is ever handed to phones:
            # plain HTTP on a venue network is not offered, and nothing is guessed.
            for host in ('192.168.1.20:8080', '10.0.0.7', '172.20.4.9:8080', '169.254.10.2:8080', 'event-laptop.local:8080',
                         'event.example.com', '203.0.113.9:8080', '8.8.8.8', 'evil.example.org', '', 'bad host', '192.168.1.20:99999',
                         '134744072:8080', '0x8080808', '0', 'eventmarshal:8080', 'event-laptop', '192.168.1.20.example.org', '.local'):
                with self.assertRaises(registration_desk.Conflict, msg=host):
                    origin(local, host)
            # A hosted deployment must state its address.
            for host in ('192.168.1.20:8080', 'event.example.com'):
                with self.assertRaises(registration_desk.Conflict, msg=host):
                    origin(hosted, host)
            os.environ['EVENTMARSHAL_PUBLIC_URL'] = 'https://event.example.com/'
            self.assertEqual(origin(hosted, 'event.example.com'), 'https://event.example.com')
            self.assertEqual(origin(local, '192.168.1.20:8080'), 'https://event.example.com')
            # A configured address must be a complete web address.
            for value in ('event.example.com', 'ftp://event.example.com', 'https://', 'javascript:alert(1)',
                          'https://event.example.com/path?x#y', 'https://event.example.com?x=1', 'https://event.example.com#top',
                          'https://user:secret@event.example.com', 'https://event.example.com:99999',
                          'https://event.example.com:abc', 'https://event .example.com', 'https://event.example.com\nx',
                          'https://event.example.com#', 'https://event.example.com?', 'https://event.example.com/#'):
                os.environ['EVENTMARSHAL_PUBLIC_URL'] = value
                with self.assertRaises(registration_desk.Conflict, msg=value):
                    origin(hosted, 'event.example.com')
            # Plain HTTP is refused for any address other than this computer.
            for value in ('http://192.168.1.20:8080', 'http://event.example.com', 'http://event-laptop.local'):
                os.environ['EVENTMARSHAL_PUBLIC_URL'] = value
                with self.assertRaises(registration_desk.Conflict, msg=value):
                    origin(local, 'event-laptop')
            os.environ['EVENTMARSHAL_PUBLIC_URL'] = 'http://localhost:8080'
            self.assertEqual(origin(local, 'event-laptop'), 'http://localhost:8080')
            os.environ['EVENTMARSHAL_PUBLIC_URL'] = 'https://event.example.com:8443/desk/'
            self.assertEqual(origin(hosted, 'event.example.com'), 'https://event.example.com:8443/desk')
            os.environ.pop('EVENTMARSHAL_PUBLIC_URL')
            self.assertEqual(origin(local, 'LOCALHOST:8080'), 'http://LOCALHOST:8080')

    def test_qr_uses_one_time_token_and_preserves_existing_password(self):
        issued = self.command('issue', pair=1, member=1)
        qr = self.command('qr', pair=1, member=1)
        self.assertNotIn(issued['password'], qr['link'])
        self.assertIn(b'<svg', base64.b64decode(qr['qr_image'].split(',', 1)[1]))
        code = urlsplit(qr['link']).fragment
        _, headers = self.f.post(REDEEM, {'code': code}, context=None)
        cookie = next(item.split(';')[0] for item in headers['set-cookie'] if item.startswith('pp_access='))
        data, _ = self.f.get('/api/participant/state', cookie=cookie)
        self.assertEqual(data['participant']['pair'], 1)
        self.f.post(REDEEM, {'code': code}, context=None, status=403)
        self.assertTrue(self.f.login(issued['password']))
        second = self.command('qr', pair=1, member=1)
        self.command('reset', pair=1, member=1)
        self.f.post(REDEEM, {'code': urlsplit(second['link']).fragment}, context=None, status=403)

    def test_full_team_swap_preserves_each_checkin(self):
        self.command('register', pair=2, member=1, name='Second Example', checked_in=True)
        self.command('swap', pair=1, member=1, to_pair=2, to_member=1)
        first, second = self.snapshot()['teams'][:2]
        self.assertEqual(first['members'][0]['name'], 'Second Example')
        self.assertTrue(first['members'][0]['checked_in'])
        self.assertEqual(second['members'][0]['name'], 'Live Test Person')
        self.assertFalse(second['members'][0]['checked_in'])

    def test_qr_rejects_expiry_and_workspace_switch(self):
        qr = self.command('qr', pair=1, member=1)
        with S.AUTH_DB:
            S.AUTH_DB.execute('UPDATE registration_links SET expires=0')
        self.f.post(REDEEM, {'code': urlsplit(qr['link']).fragment}, context=None, status=403)
        qr = self.command('qr', pair=1, member=1)
        self.f.switch('rehearsal')
        self.f.post(REDEEM, {'code': urlsplit(qr['link']).fragment}, context=None, status=403)

    def test_qr_opens_participant_from_an_existing_guest_session(self):
        guest = self.f.login(S.CFG['guest_password'])
        qr = self.command('qr', pair=1, member=1)
        code = urlsplit(qr['link']).fragment
        result, headers = self.f.post(REDEEM, {'code': code}, cookie=guest,
            headers={'Origin': 'https://event.example.com', 'Sec-Fetch-Site': 'same-origin',
                     'X-Access-Context': ''}, context=None)
        self.assertEqual(result['next'], '/participant')
        cookie = next(item.split(';')[0] for item in headers['set-cookie'] if item.startswith('pp_access='))
        data, _ = self.f.get('/api/participant/state', cookie=cookie)
        self.assertEqual(data['participant']['pair'], 1)
        self.assertFalse(self.f.get('/api/access/me', cookie=guest)[0]['authenticated'])
        self.f.post(REDEEM, {'code': code}, context=None, status=403)

    def test_qr_preserves_staff_session_and_keeps_link_usable(self):
        qr = self.command('qr', pair=1, member=1)
        code = urlsplit(qr['link']).fragment
        self.f.post(REDEEM, {'code': code}, cookie=self.desk, headers={'X-Access-Context': ''},
                    context=None, status=409)
        self.f.get(PATH, cookie=self.desk)
        self.f.post(REDEEM, {'code': code}, context=None)

    def test_qr_cannot_replace_a_different_participant(self):
        self.command('register', pair=2, member=1, name='Second Example')
        other = self.f.login(self.command('issue', pair=2, member=1)['password'])
        qr = self.command('qr', pair=1, member=1)
        code = urlsplit(qr['link']).fragment
        self.f.post(REDEEM, {'code': code}, cookie=other, context=None, status=409)
        self.assertEqual(self.f.get('/api/access/me', cookie=other)[0]['pair'], 2)
        self.f.post(REDEEM, {'code': code}, context=None)

    def test_registration_role_cannot_manage_scoring_or_accounts(self):
        self.f.get('/api/desk/scores', cookie=self.desk, status=403)
        self.f.get('/api/admin/credentials', cookie=self.desk, status=403)
        self.f.get('/api/event', cookie=self.desk, status=403)
        self.f.post('/api/desk/clock', {'action':'start'}, cookie=self.desk, status=403)
        participant = self.f.login(self.f.issue('participant', pair=1, member=1))
        self.f.get(PATH, cookie=participant, status=403)
        self.f.post(PATH, {'action':'issue','pair':1,'member':1}, cookie=participant, status=403)

    def test_registration_password_is_created_live_and_never_revealed(self):
        credentials = '/api/admin/credentials'
        issued, _ = self.f.post(credentials, {'action': 'create', 'role': 'registration',
                                             'label': 'Rehearsal Registration Desk'}, cookie=self.f.admin)
        self.assertIsNone(issued['password'])
        self.assertNotIn('issuance_grant', issued)
        cid = issued['credential']['id']
        self.f.post(credentials, {'action': 'create', 'role': 'registration', 'label': 'Chosen by Admin',
                                  'password': 'Admin-chosen-password'}, cookie=self.f.admin, status=400)
        issued['password'] = workspace.access.give_test_password(cid)
        self.f.switch('rehearsal')
        self.f.post(credentials, {'action':'create','role':'registration','label':'Rejected shared change'},cookie=self.f.admin,status=409)
        desk = self.f.login(issued['password'])
        reveal = {'action': 'reveal', 'id': cid}
        self.f.post(credentials, reveal, cookie=desk, status=403)
        self.f.post(credentials, reveal, status=401)
        refused, _ = self.f.post(credentials, reveal, cookie=self.f.admin, status=409)
        self.assertIn('invite', refused['error'])
        self.assertNotIn(issued['password'], str(self.f.get(credentials, cookie=self.f.admin)[0]))
        self.assertNotIn(issued['password'], str(tuple(S.AUTH_DB.execute(
            'SELECT * FROM access_credentials WHERE id=?', (cid,)).fetchone())))
        self.f.get(PATH, cookie=desk)
        self.f.switch('live')
        self.f.get(PATH, cookie=desk)
        self.f.post(credentials, {'action': 'revoke', 'id': cid}, cookie=self.f.admin)
        self.f.post(credentials, reveal, cookie=self.f.admin, status=404)

    def test_staff_login_never_makes_a_password_revealable(self):
        credentials = '/api/admin/credentials'
        password = self.f.issue('judge', station=1)
        with S.AUTH_DB:
            row = S.AUTH_DB.execute("SELECT id,revision,password_hash FROM access_credentials WHERE role='judge'").fetchone()
            S.AUTH_DB.execute('UPDATE access_credentials SET password_box=NULL WHERE id=?', (row['id'],))
        reveal = {'action': 'reveal', 'id': row['id']}
        self.f.post(credentials, reveal, cookie=self.f.admin, status=409)
        judge = self.f.login(password)
        self.f.post(credentials, reveal, cookie=self.f.admin, status=409)
        saved = S.AUTH_DB.execute('SELECT id,revision,password_hash,password_box FROM access_credentials WHERE id=?', (row['id'],)).fetchone()
        self.assertEqual(tuple(saved)[:3], tuple(row))
        self.assertIsNone(saved['password_box'])
        self.assertEqual(self.f.get('/api/access/me', cookie=judge)[0]['station'], 1)
        self.f.switch('rehearsal')
        self.f.post(credentials, reveal, cookie=self.f.admin, status=404)
