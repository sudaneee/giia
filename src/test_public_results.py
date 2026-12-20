import copy
from datetime import date
from unittest import mock

from django.conf import settings
from django.test import TestCase, override_settings
from django.urls import reverse

from .models import (
    EYFSAssessment, EYFSSkill, EYFSSkillArea, MidTermResult, Result,
    SchoolClass, Section, Session, Student, Subject, TahfeezResult, Term,
)

# The site-wide data_processor needs website CMS rows (GeneralInformation,
# Picture...) that an empty test DB doesn't have, so drop it for these tests.
TEMPLATES_NO_CMS = copy.deepcopy(settings.TEMPLATES)
for _engine in TEMPLATES_NO_CMS:
    _cps = _engine.get('OPTIONS', {}).get('context_processors', [])
    _engine['OPTIONS']['context_processors'] = [cp for cp in _cps if 'data_processor' not in cp]


@override_settings(TEMPLATES=TEMPLATES_NO_CMS)
class PublicResultCheckerTests(TestCase):
    def setUp(self):
        self.session = Session.objects.create(name='2026/2027', start_date=date(2026, 9, 1),
                                              end_date=date(2027, 7, 31), current=True)
        self.term = Term.objects.create(name='First Term', session=self.session,
                                        start_date=date(2026, 9, 7), end_date=date(2026, 12, 18))
        self.other_session = Session.objects.create(name='2025/2026', start_date=date(2025, 9, 1),
                                                    end_date=date(2026, 7, 31))
        self.other_term = Term.objects.create(name='First Term', session=self.other_session,
                                              start_date=date(2025, 9, 7), end_date=date(2025, 12, 18))

        primary = Section.objects.create(name='PRIMARY')
        kg = Section.objects.create(name='KINDERGARTEN')
        self.primary1 = SchoolClass.objects.create(name='Primary 1', level='Primary 1', section=primary)
        self.primary2 = SchoolClass.objects.create(name='Primary 2', level='Primary 2', section=primary)
        self.kg_class = SchoolClass.objects.create(name='Kindergarten', level='KG', section=kg)
        self.maths = Subject.objects.create(name='Mathematics')

        # Promoted: now in Primary 2, but this term's result was recorded in Primary 1.
        self.pupil = Student.objects.create(admission_number='GIIA/001', first_name='Amina',
                                            last_name='Bello', gender='Female', enrolled_class=self.primary2)
        Result.objects.create(student=self.pupil, subject=self.maths, class_assigned=self.primary1,
                              session=self.session, term=self.term, ca1_marks=8, ca2_marks=9,
                              home_work_marks=5, activity_marks=5, exam_marks=50)

        self.kg_child = Student.objects.create(admission_number='GIIA/002', first_name='Yusuf',
                                               last_name='Sani', gender='Male', enrolled_class=self.kg_class)
        area = EYFSSkillArea.objects.create(name='ENGLISH', order=1, level='KINDERGARTEN')
        skill = EYFSSkill.objects.create(area=area, name='Listening skills', term_number=1, order=1)
        EYFSAssessment.objects.create(student=self.kg_child, skill=skill, class_assigned=self.kg_class,
                                      session=self.session, term=self.term, rating='S')

    def params(self, **overrides):
        p = {'session': self.session.pk, 'term': self.term.pk, 'type': 'term', 'reg_no': 'GIIA/001'}
        p.update(overrides)
        return p

    def test_form_page_renders(self):
        response = self.client.get(reverse('check-result'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Check Your Child's Result")
        self.assertContains(response, 'name="reg_no"')
        self.assertContains(response, 'Mid-Term')

    def test_end_of_term_result_uses_class_on_record(self):
        response = self.client.get(reverse('check-result-view'), self.params())
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, 'src/display_class_results.html')
        self.assertEqual(response.context['school_class'], self.primary1)
        self.assertContains(response, 'Mathematics')
        self.assertContains(response, 'Download PDF')
        self.assertContains(response, reverse('check-result-pdf'))
        # Staff-only download links must not appear on the public page.
        self.assertNotContains(response, '/school/results/download')

    def test_reg_no_is_case_and_space_insensitive(self):
        response = self.client.get(reverse('check-result-view'), self.params(reg_no='  giia/001 '))
        self.assertTemplateUsed(response, 'src/display_class_results.html')

    def test_kindergarten_child_gets_eyfs_report_automatically(self):
        response = self.client.get(reverse('check-result-view'), self.params(reg_no='GIIA/002'))
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, 'src/display_class_eyfs_results.html')
        self.assertContains(response, 'EYFS REPORT SHEET')
        self.assertContains(response, 'Listening skills')
        self.assertNotContains(response, '/school/eyfs/download')

    def test_midterm_result(self):
        MidTermResult.objects.create(student=self.pupil, subject=self.maths, class_assigned=self.primary1,
                                     session=self.session, term=self.term, score=15, achievement='Good')
        response = self.client.get(reverse('check-result-view'), self.params(type='midterm'))
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, 'src/display_midterm_results.html')
        self.assertNotContains(response, '/school/midterm-results/download')

    def test_tahfeez_result(self):
        TahfeezResult.objects.create(student=self.pupil, subject=self.maths, class_assigned=self.primary1,
                                     session=self.session, term=self.term, marks=80)
        response = self.client.get(reverse('check-result-view'), self.params(type='tahfeez'))
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, 'src/display_class_results_tahfeez.html')
        self.assertContains(response, 'Download PDF')

    def test_unknown_reg_no_shows_friendly_message(self):
        response = self.client.get(reverse('check-result-view'), self.params(reg_no='NOPE/999'))
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, 'website/check-result.html')
        self.assertContains(response, 'No student found with reg no')

    def test_unpublished_result_shows_friendly_message(self):
        response = self.client.get(reverse('check-result-view'), self.params(type='midterm'))
        self.assertTemplateUsed(response, 'website/check-result.html')
        self.assertContains(response, 'No Mid-Term result has been published')

    def test_unpublished_type_offers_available_results(self):
        MidTermResult.objects.create(student=self.pupil, subject=self.maths, class_assigned=self.primary1,
                                     session=self.session, term=self.term, score=15, achievement='Good')
        Result.objects.filter(student=self.pupil).delete()
        response = self.client.get(reverse('check-result-view'), self.params(type='term'))
        self.assertContains(response, 'No End of Term result has been published')
        self.assertContains(response, 'These results are available instead')
        self.assertContains(response, 'View Mid-Term Result')
        self.assertContains(response, 'type=midterm')
        self.assertNotContains(response, 'View Tahfeez Result')

    def test_term_from_another_session_is_rejected(self):
        response = self.client.get(reverse('check-result-view'), self.params(term=self.other_term.pk))
        self.assertTemplateUsed(response, 'website/check-result.html')
        self.assertContains(response, 'does not belong to')

    def test_missing_fields_and_bad_ids(self):
        for params in ({}, self.params(session='abc'), self.params(type='hack'), self.params(term='99999')):
            response = self.client.get(reverse('check-result-view'), params)
            self.assertEqual(response.status_code, 200)
            self.assertTemplateUsed(response, 'website/check-result.html')

    def test_pdf_download(self):
        with mock.patch('weasyprint.HTML', create=True) as html:
            html.return_value.write_pdf.return_value = b'%PDF-fake'
            response = self.client.get(reverse('check-result-pdf'), self.params(reg_no='GIIA/002'))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response['Content-Type'], 'application/pdf')
        self.assertIn('Yusuf_Sani_First_Term_EYFS.pdf', response['Content-Disposition'])
        rendered = html.call_args.kwargs['string']
        self.assertIn('EYFS REPORT SHEET', rendered)
        self.assertNotIn('Download PDF', rendered)  # no buttons inside the PDF itself

    def test_old_token_checker_redirects(self):
        response = self.client.get(reverse('result_checker'))
        self.assertRedirects(response, reverse('check-result'), fetch_redirect_response=False)
