import copy
from datetime import date

from django.conf import settings
from django.contrib.auth.models import User
from django.test import TestCase, override_settings
from django.urls import reverse

from .models import Session, Term

# The site-wide data_processor needs website CMS rows (GeneralInformation,
# Picture...) that an empty test DB doesn't have, so drop it for these tests.
TEMPLATES_NO_CMS = copy.deepcopy(settings.TEMPLATES)
for _engine in TEMPLATES_NO_CMS:
    _cps = _engine.get('OPTIONS', {}).get('context_processors', [])
    _engine['OPTIONS']['context_processors'] = [cp for cp in _cps if 'data_processor' not in cp]


@override_settings(TEMPLATES=TEMPLATES_NO_CMS)
class SystemSettingsTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user('admin1', password='pw')
        self.client.login(username='admin1', password='pw')
        self.old = Session.objects.create(name='2025/2026', start_date=date(2025, 9, 1),
                                          end_date=date(2026, 7, 31), current=False)
        self.session = Session.objects.create(name='2026/2027', start_date=date(2026, 9, 1),
                                              end_date=date(2027, 7, 31), current=True)
        self.term = Term.objects.create(name='First Term', session=self.session,
                                        start_date=date(2026, 9, 7), end_date=date(2026, 12, 18))
        self.url = reverse('system_settings')

    def test_requires_login(self):
        self.client.logout()
        self.assertEqual(self.client.get(self.url).status_code, 302)

    def test_page_lists_current_session_terms(self):
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'First Term')
        self.assertContains(response, f'resumption_{self.term.pk}')

    def test_save_resumption_date(self):
        response = self.client.post(self.url, {
            'action': 'terms',
            f'start_date_{self.term.pk}': '2026-09-07',
            f'end_date_{self.term.pk}': '2026-12-19',
            f'resumption_{self.term.pk}': '2027-01-12',
        })
        self.assertRedirects(response, self.url)
        self.term.refresh_from_db()
        self.assertEqual(self.term.end_date, date(2026, 12, 19))
        self.assertEqual(self.term.next_term_resupmtion, date(2027, 1, 12))

    def test_resumption_before_closing_is_rejected(self):
        self.client.post(self.url, {
            'action': 'terms',
            f'start_date_{self.term.pk}': '2026-09-07',
            f'end_date_{self.term.pk}': '2026-12-18',
            f'resumption_{self.term.pk}': '2026-12-01',
        })
        self.term.refresh_from_db()
        self.assertIsNone(self.term.next_term_resupmtion)

    def test_switch_current_session(self):
        self.client.post(self.url, {'action': 'session', 'current_session': self.old.pk})
        self.old.refresh_from_db()
        self.session.refresh_from_db()
        self.assertTrue(self.old.current)
        self.assertFalse(self.session.current)

    def test_term_form_saves_resumption(self):
        self.client.post(reverse('term_update', args=[self.term.pk]), {
            'name': 'First Term', 'session': self.session.pk,
            'start_date': '2026-09-07', 'end_date': '2026-12-18',
            'next_term_resupmtion': '2027-01-13',
        })
        self.term.refresh_from_db()
        self.assertEqual(self.term.next_term_resupmtion, date(2027, 1, 13))
