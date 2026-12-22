import copy
import io
from datetime import date
from decimal import Decimal

import openpyxl
from django.conf import settings
from django.contrib.auth.models import User
from django.test import TestCase, override_settings
from django.urls import reverse

from .models import (
    FeeComponent, FeeStructure, FeeWaiverApproval, Payment, SchoolClass,
    Section, Session, Student, Term,
)

# The site-wide data_processor needs website CMS rows that an empty test DB
# doesn't have, so drop it for these tests.
TEMPLATES_NO_CMS = copy.deepcopy(settings.TEMPLATES)
for _engine in TEMPLATES_NO_CMS:
    _cps = _engine.get('OPTIONS', {}).get('context_processors', [])
    _engine['OPTIONS']['context_processors'] = [cp for cp in _cps if 'data_processor' not in cp]


@override_settings(TEMPLATES=TEMPLATES_NO_CMS)
class WaiverTestBase(TestCase):
    def setUp(self):
        self.user = User.objects.create_user('bursar', password='pw')
        self.client.login(username='bursar', password='pw')
        self.session = Session.objects.create(name='2026/2027', start_date=date(2026, 9, 1),
                                              end_date=date(2027, 7, 31), current=True)
        self.first = Term.objects.create(name='First Term', session=self.session,
                                         start_date=date(2026, 9, 7), end_date=date(2026, 12, 18))
        self.second = Term.objects.create(name='Second Term', session=self.session,
                                          start_date=date(2027, 1, 12), end_date=date(2027, 4, 1))
        self.other_session = Session.objects.create(name='2025/2026', start_date=date(2025, 9, 1),
                                                    end_date=date(2026, 7, 31))
        self.old_term = Term.objects.create(name='Third Term', session=self.other_session,
                                            start_date=date(2026, 4, 20), end_date=date(2026, 7, 20))
        self.section = Section.objects.create(name='PRIMARY')
        self.boys = SchoolClass.objects.create(name='BASIC 1 BOYS', level='B1', section=self.section)
        self.girls = SchoolClass.objects.create(name='BASIC 1 GIRLS', level='B1', section=self.section)
        self.ali = Student.objects.create(admission_number='GIIA-1', first_name='Ali', last_name='Musa',
                                          enrolled_class=self.boys)
        self.zara = Student.objects.create(admission_number='GIIA-2', first_name='Zara', last_name='Bala',
                                           enrolled_class=self.girls)
        self.umar = Student.objects.create(admission_number='GIIA-3', first_name='Umar', last_name='Sani',
                                           enrolled_class=self.boys)

    def waiver(self, student, term, pct=100, status='active'):
        return FeeWaiverApproval.objects.create(student=student, session=term.session, term=term,
                                                waiver_percentage=pct, status=status, approved_by=self.user)


class RenewWaiversTests(WaiverTestBase):
    def test_lists_source_waivers_and_marks_existing(self):
        a = self.waiver(self.ali, self.first)
        self.waiver(self.zara, self.first, pct=50)
        expired = self.waiver(self.umar, self.first, status='expired')
        self.waiver(self.zara, self.second, pct=50)  # already renewed

        response = self.client.get(reverse('waiver_renew'), {'from_term': self.first.pk, 'to_term': self.second.pk})
        self.assertEqual(response.status_code, 200)
        rows = {r['waiver'].student_id: r for r in response.context['rows']}
        self.assertEqual(len(rows), 3)
        self.assertTrue(rows[self.ali.pk]['checked'])
        self.assertIsNotNone(rows[self.zara.pk]['existing'])
        self.assertFalse(rows[self.zara.pk]['checked'])
        self.assertFalse(rows[self.umar.pk]['checked'])  # expired starts unticked
        self.assertContains(response, f'value="{a.pk}" checked')
        self.assertNotContains(response, f'value="{expired.pk}" checked')
        self.assertContains(response, 'Already has a 50% waiver')

    def test_renew_creates_new_term_waivers_and_keeps_history(self):
        a = self.waiver(self.ali, self.first, pct=100)
        z = self.waiver(self.zara, self.first, pct=50)
        u = self.waiver(self.umar, self.first, pct=100)
        response = self.client.post(reverse('waiver_renew'), {
            'from_term': self.first.pk, 'to_term': self.second.pk,
            'renew': [a.pk, z.pk],               # Umar unticked
            f'pct_{a.pk}': '100', f'pct_{z.pk}': '75',   # Zara's % changed
            f'pct_{u.pk}': '100',
        })
        self.assertEqual(response.status_code, 302)

        renewed = {w.student_id: w for w in FeeWaiverApproval.objects.filter(term=self.second)}
        self.assertEqual(set(renewed), {self.ali.pk, self.zara.pk})
        self.assertEqual(renewed[self.zara.pk].waiver_percentage, 75)
        self.assertEqual(renewed[self.ali.pk].session, self.session)
        self.assertEqual(renewed[self.ali.pk].status, 'active')
        self.assertEqual(renewed[self.ali.pk].approved_by, self.user)
        # Last term's records are untouched.
        self.assertEqual(FeeWaiverApproval.objects.filter(term=self.first).count(), 3)
        z.refresh_from_db()
        self.assertEqual((z.term, z.waiver_percentage), (self.first, 50))

    def test_renew_across_sessions_and_skips_duplicates(self):
        a = self.waiver(self.ali, self.old_term)
        z = self.waiver(self.zara, self.old_term)
        self.waiver(self.zara, self.first, pct=50)
        self.client.post(reverse('waiver_renew'), {
            'from_term': self.old_term.pk, 'to_term': self.first.pk, 'renew': [a.pk, z.pk],
        })
        new = FeeWaiverApproval.objects.filter(term=self.first)
        self.assertEqual(new.count(), 2)
        self.assertEqual(new.get(student=self.ali).session, self.session)
        self.assertEqual(new.get(student=self.zara).waiver_percentage, 50)  # existing kept

    def test_same_term_and_bad_input_rejected(self):
        a = self.waiver(self.ali, self.first)
        self.client.post(reverse('waiver_renew'), {'from_term': self.first.pk, 'to_term': self.first.pk, 'renew': [a.pk]})
        self.client.post(reverse('waiver_renew'), {'from_term': '', 'to_term': self.second.pk, 'renew': [a.pk]})
        self.client.post(reverse('waiver_renew'), {'from_term': self.first.pk, 'to_term': self.second.pk,
                                                   'renew': [a.pk], f'pct_{a.pk}': '33'})
        self.assertEqual(FeeWaiverApproval.objects.count(), 2)
        self.assertEqual(FeeWaiverApproval.objects.get(term=self.second).waiver_percentage, 100)  # bad % ignored


class WaiverEditLockTests(WaiverTestBase):
    def test_edit_cannot_move_waiver_to_another_term_or_student(self):
        w = self.waiver(self.ali, self.first, pct=100)
        self.client.post(reverse('waiver_update', args=[w.pk]), {
            'student': self.zara.pk, 'session': self.other_session.pk, 'term': self.second.pk,
            'waiver_percentage': '50', 'status': 'expired',
        })
        w.refresh_from_db()
        self.assertEqual((w.student, w.session, w.term), (self.ali, self.session, self.first))
        self.assertEqual((w.waiver_percentage, w.status), (50, 'expired'))

    def test_edit_page_shows_locked_fields_and_renew_link(self):
        w = self.waiver(self.ali, self.first)
        response = self.client.get(reverse('waiver_update', args=[w.pk]))
        self.assertNotContains(response, 'name="term"')
        self.assertNotContains(response, 'name="student"')
        self.assertContains(response, f"{reverse('waiver_renew')}?from_term={self.first.pk}")

    def test_create_duplicate_shows_message_not_error(self):
        self.waiver(self.ali, self.first, pct=50)
        response = self.client.post(reverse('waiver_create'), {
            'student': self.ali.pk, 'session': self.session.pk, 'term': self.first.pk, 'waiver_percentage': '100',
        })
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'already has a 50% waiver')
        self.assertEqual(FeeWaiverApproval.objects.count(), 1)

    def test_create_rejects_term_from_other_session(self):
        response = self.client.post(reverse('waiver_create'), {
            'student': self.ali.pk, 'session': self.session.pk, 'term': self.old_term.pk, 'waiver_percentage': '100',
        })
        self.assertContains(response, 'does not belong to')
        self.assertFalse(FeeWaiverApproval.objects.exists())

    def test_create_ok(self):
        response = self.client.post(reverse('waiver_create'), {
            'student': self.ali.pk, 'session': self.session.pk, 'term': self.first.pk, 'waiver_percentage': '50',
        })
        self.assertRedirects(response, reverse('waiver_list'), fetch_redirect_response=False)
        self.assertEqual(FeeWaiverApproval.objects.get().waiver_percentage, 50)


class WaiverReportTests(WaiverTestBase):
    def setUp(self):
        super().setUp()
        fee = FeeStructure.objects.create(section=self.section, session=self.session, term_group='first',
                                          student_type='returning', total_amount=Decimal('91930.90'))
        FeeComponent.objects.create(fee_structure=fee, name='Tuition', amount=Decimal('42630.90'), category='tuition')
        FeeComponent.objects.create(fee_structure=fee, name='Feeding', amount=Decimal('49300.00'), category='feeding')
        FeeStructure.objects.filter(pk=fee.pk).update(total_amount=Decimal('91930.90'))
        fee.refresh_from_db()
        self.waiver(self.ali, self.first, pct=100)     # paid
        self.waiver(self.zara, self.first, pct=50)     # paid
        self.waiver(self.umar, self.first, pct=100)    # not paid yet
        self.waiver(self.ali, self.second, pct=100)    # other term
        Payment.objects.create(student=self.ali, fee_structure=fee, amount_paid=Decimal('49300.00'),
                               payment_method='bank_transfer', status='paid', session=self.session, term=self.first)
        Payment.objects.create(student=self.zara, fee_structure=fee, amount_paid=Decimal('70615.45'),
                               payment_method='bank_transfer', status='paid', session=self.session, term=self.first)
        Payment.objects.create(student=self.umar, fee_structure=fee, amount_paid=Decimal('49300.00'),
                               payment_method='bank_transfer', status='pending', session=self.session, term=self.first)
        Payment.objects.create(student=self.zara, fee_structure=fee, amount_paid=Decimal('12000.00'),
                               payment_method='waiver', status='paid', session=self.other_session, term=self.old_term)

    def test_report_for_term(self):
        response = self.client.get(reverse('waiver_report'), {'term': self.first.pk})
        self.assertEqual(response.status_code, 200)
        rows = {r['student'].pk: r for r in response.context['rows']}
        self.assertEqual(set(rows), {self.ali.pk, self.zara.pk, self.umar.pk})
        self.assertEqual(rows[self.ali.pk]['waived'], Decimal('42630.90'))
        self.assertEqual(rows[self.ali.pk]['payment_status'], 'Fully paid')
        self.assertEqual(rows[self.zara.pk]['waived'], Decimal('21315.45'))
        self.assertEqual(rows[self.zara.pk]['payment_status'], 'Fully paid')
        self.assertIsNone(rows[self.umar.pk]['waived'])  # only a pending (unpaid) checkout
        self.assertEqual(rows[self.umar.pk]['payment_status'], 'Not paid yet')
        self.assertEqual(response.context['total_waived'], Decimal('63946.35'))
        self.assertEqual(response.context['unpaid_count'], 1)
        per_class = dict(response.context['per_class'])
        self.assertEqual(per_class['BASIC 1 BOYS A']['count'], 2)
        self.assertEqual(per_class['BASIC 1 GIRLS A']['waived'], Decimal('21315.45'))
        self.assertContains(response, '63,946.35')
        self.assertEqual(response.context['legacy'], [])

    def test_class_and_session_filters(self):
        response = self.client.get(reverse('waiver_report'), {'session': self.session.pk, 'class': self.boys.pk})
        self.assertEqual(len(response.context['rows']), 3)  # Ali x2 terms + Umar
        self.assertTrue(all(r['school_class'] == self.boys for r in response.context['rows']))

    def test_default_is_current_session_and_legacy_rows_shown_for_their_term(self):
        response = self.client.get(reverse('waiver_report'))
        self.assertEqual(response.context['selected_session'], self.session)
        self.assertEqual(len(response.context['rows']), 4)
        response = self.client.get(reverse('waiver_report'), {'term': self.old_term.pk})
        self.assertEqual(len(response.context['legacy']), 1)
        self.assertEqual(response.context['legacy_total'], Decimal('12000.00'))

    def test_excel_export(self):
        response = self.client.get(reverse('waiver_report_export'), {'term': self.first.pk})
        self.assertEqual(response.status_code, 200)
        self.assertIn('.xlsx', response['Content-Disposition'])
        wb = openpyxl.load_workbook(io.BytesIO(response.content))
        self.assertEqual(wb.sheetnames, ['Waivers', 'By class'])
        ws = wb['Waivers']
        self.assertEqual(ws['A3'].value, 'Student')
        names = [ws.cell(row=r, column=1).value for r in range(4, 7)]
        self.assertEqual(sorted(names), ['Ali Musa', 'Umar Sani', 'Zara Bala'])
        self.assertEqual(ws.cell(row=ws.max_row, column=10).value, 63946.35)
