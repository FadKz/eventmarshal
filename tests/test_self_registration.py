"""Self-registration: a public form, an emailed confirmation link, then a place and a sign-in."""
import re
from unittest.mock import patch

import event_config
import event_record
import self_registration
import test_account_links as links

S = links.S
access = links.access


class SelfRegistration(links.base.unittest.TestCase):
    # Borrow the helpers without running the AccountLinks tests again.
    setUp_links = links.AccountLinks.setUp
    setUp_base = links.AccountLinks.setUp_base
    request = links.AccountLinks.request
    login = links.AccountLinks.login
    issue = links.AccountLinks.issue
    call = links.AccountLinks.call
    anonymous = links.AccountLinks.anonymous

    def setUp(self):
        self.setUp_links()
        for target, value, replacement in (
                (self_registration.event_mail, 'configured', lambda: True),
                (self_registration.event_mail, 'send_system', lambda s, to, subject, body: self.sent.append((to, subject, body)) or 'sent'),
                (self_registration.threading, 'Thread', links.Immediate)):
            p = patch.object(target, value, replacement)
            p.start(); self.addCleanup(p.stop)
        # A General event: no judging, one person per place.
        record = event_record.get(S)
        event_record.save(S, {'type': 'general'}, record['revision'], 'test', starter_agenda=True)
        event_config.save_roster(S, [], allow_empty=True)
        event_config.update(S, {'participant_count': 1, 'team_size': 1, 'judge_count': 0})

    def open(self, **values):
        current, _ = self.call('GET', '/api/admin/signup')
        body = dict({'open': True}, **values, revision=current['settings']['revision'])
        data, _ = self.call('POST', '/api/admin/signup', body)
        return data

    def link(self):
        url = next(l for l in self.sent[-1][2].splitlines() if '/welcome#signup=' in l)
        return re.search(r'#signup=([A-Za-z0-9_-]{43})$', url).group(1)

    def register(self, status=200, **fields):
        body = dict({'name': 'Ada Example', 'email': 'ada@example.com'}, **fields)
        return self.anonymous('/api/access/signup/start', body, status=status)[0]

    def test_closed_until_admin_opens_it(self):
        view, _ = self.anonymous_get('/api/access/signup')
        self.assertFalse(view['open'])
        self.register(status=409)
        self.assertEqual(self.sent, [])

    def anonymous_get(self, path):
        code, data, _ = access.request('GET', path)
        self.assertEqual(code, 200, data)
        return data, None

    def test_register_confirm_and_sign_in(self):
        self.open(capacity=5, consent='I agree to share my details with the organisers.',
                  fields=[{'id': 'diet', 'label': 'Dietary needs', 'required': False}])
        view, _ = self.anonymous_get('/api/access/signup')
        self.assertEqual((view['open'], view['fields'][0]['label']), (True, 'Dietary needs'))
        refused = self.register(status=400)
        self.assertIn('agree', refused['error'])
        sent = self.register(consent=True, organisation='Acme', answers={'diet': 'Vegetarian'})
        self.assertIn('Check your email', sent['message'])
        # Nothing exists until the link is used.
        self.assertEqual(event_config.list_roster(S), [])
        token = self.link()
        peek, _ = self.anonymous('/api/access/signup/peek', {'token': token})
        self.assertEqual(peek['name'], 'Ada Example')
        me, cookie = self.anonymous('/api/access/signup/confirm', {'token': token})
        self.assertEqual(me['assurance'], 'email')
        self.assertEqual(self.call('GET', '/api/access/me', cookie=cookie)[0]['role'], 'participant')
        row = event_config.roster_row(S, 1)
        self.assertEqual((row['members'][0]['name'], row['partner']), ('Ada Example', 'Acme'))
        self.anonymous('/api/access/signup/confirm', {'token': token}, status=403)
        admin, _ = self.call('GET', '/api/admin/signup')
        self.assertEqual(admin['registered'], 1)
        csv_text, _ = self.call('GET', '/api/admin/signup.csv')
        self.assertIn('Ada Example,ada@example.com,Acme,Vegetarian,yes', csv_text if isinstance(csv_text, str) else csv_text.decode())

    def test_a_known_address_gets_a_sign_in_email_and_no_second_place(self):
        self.open()
        self.register()
        self.anonymous('/api/access/signup/confirm', {'token': self.link()})
        before = len(self.sent)
        answer = self.register()
        self.assertIn('Check your email', answer['message'])
        self.assertEqual(len(self.sent), before + 1)
        self.assertIn('already registered', self.sent[-1][2])
        self.assertIn('/welcome#email=', self.sent[-1][2])
        self.assertEqual(len([m for r in event_config.list_roster(S) for m in r['members'] if m['name']]), 1)

    def test_a_registered_person_signs_in_later_by_email(self):
        self.open()
        self.register()
        self.anonymous('/api/access/signup/confirm', {'token': self.link()})
        flow, _ = self.anonymous('/api/access/email/start', {'email': 'ada@example.com'})
        code = re.search(r'code is: (\d{6})', self.sent[-1][2]).group(1)
        me, cookie = self.anonymous('/api/access/email/verify', {'flow': flow['flow'], 'code': code})
        self.assertEqual(self.call('GET', '/api/access/me', cookie=cookie)[0]['role'], 'participant')

    def test_the_email_carries_no_form_text_and_removed_people_leave_no_answers(self):
        self.open()
        self.register(name='Claim your prize at evil.example')
        self.assertNotIn('evil.example', self.sent[-1][2])
        self.anonymous('/api/access/signup/confirm', {'token': self.link()})
        self.assertEqual(len(self_registration.answers(S)), 1)
        # Admin removes the person: their answers go with their place.
        self.call('POST', '/api/desk/roster', {'rows': [{'pair': 1, 'partner': '', 'members': [{'id': 1, 'name': '', 'coach': 0}]}]})
        admin, _ = self.call('GET', '/api/admin/signup')
        self.assertEqual(admin['registered'], 0)
        self.assertEqual(self_registration.answers(S), {})

    def test_a_link_for_a_known_address_is_used_up(self):
        self.open()
        self.register()
        first = self.link()
        self.register(name='Ada Again')
        second = self.link()
        self.anonymous('/api/access/signup/confirm', {'token': first})
        self.anonymous('/api/access/signup/confirm', {'token': second}, status=409)
        self.anonymous('/api/access/signup/confirm', {'token': second}, status=403)

    def test_a_robot_filling_the_hidden_field_gets_nothing(self):
        self.open()
        self.register(website='http://spam.example')
        self.assertEqual(self.sent, [])

    def test_the_limit_and_new_terms_are_checked_when_the_link_is_used(self):
        self.open(capacity=1)
        self.register()
        first = self.link()
        self.register(email='ben@example.com', name='Ben Example')
        second = self.link()
        self.anonymous('/api/access/signup/confirm', {'token': first})
        self.anonymous('/api/access/signup/confirm', {'token': second}, status=409)
        self.register(email='cy@example.com', name='Cy Example', status=409)
        # Changed consent text means earlier links must agree again.
        self.open(capacity=0, consent='New terms')
        self.register(email='di@example.com', name='Di Example', consent=True)
        link = self.link()
        self.open(consent='Newer terms')
        refused, _ = self.anonymous('/api/access/signup/confirm', {'token': link}, status=409)
        self.assertIn('terms', refused['error'])

    def test_opening_needs_mail(self):
        with patch.object(self_registration.event_mail, 'configured', lambda: False):
            current, _ = self.call('GET', '/api/admin/signup')
            self.assertIn('mail', current['available'])
            self.call('POST', '/api/admin/signup', {'open': True, 'revision': 0}, status=400)
