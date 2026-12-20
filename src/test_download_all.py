import copy
import io
import re
import zipfile
from datetime import date
from unittest import mock

from django.conf import settings
from django.contrib.auth.models import User
from django.test import TestCase, override_settings
from django.urls import reverse

from website.models import Picture

from .models import (
    EYFSAssessment, EYFSSkill, EYFSSkillArea, MidTermResult, Result,
    SchoolClass, Section, Session, Student, Subject, Term,
)

# The site-wide data_processor needs website CMS rows that an empty test DB
# doesn't have, so drop it for these tests.
TEMPLATES_NO_CMS = copy.deepcopy(settings.TEMPLATES)
for _engine in TEMPLATES_NO_CMS:
    _cps = _engine.get('OPTIONS', {}).get('context_processors', [])
    _engine['OPTIONS']['context_processors'] = [cp for cp in _cps if 'data_processor' not in cp]


@override_settings(TEMPLATES=TEMPLATES_NO_CMS)
class DownloadAllZipTests(TestCase):
    """"Download All" returns a ZIP with one PDF per student, built from a
    SINGLE WeasyPrint render of the class (one render per student timed out)."""

    def setUp(self):
        User.objects.create_user('staff', password='pw')
        self.client.login(username='staff', password='pw')
        Picture.objects.create(title='logo', image='pics/logo.png')
        self.session = Session.objects.create(name='2026/2027', start_date=date(2026, 9, 1),
                                              end_date=date(2027, 7, 31), current=True)
        self.term = Term.objects.create(name='First Term', session=self.session,
                                        start_date=date(2026, 9, 7), end_date=date(2026, 12, 18))
        section = Section.objects.create(name='KINDERGARTEN')
        self.cls = SchoolClass.objects.create(name='KG Boys', level='KG', section=section)
        subject = Subject.objects.create(name='Mathematics')
        area = EYFSSkillArea.objects.create(name='ENGLISH', order=1, level='BOTH')
        skill = EYFSSkill.objects.create(area=area, name='Listening skills', term_number=1, order=1)

        self.names = []
        for i in range(3):
            s = Student.objects.create(admission_number=f'GIIA/{i}', first_name=f'Pupil{i}',
                                       last_name='Test', gender='Male', enrolled_class=self.cls)
            self.names.append(s.first_name)
            common = dict(student=s, class_assigned=self.cls, session=self.session, term=self.term)
            Result.objects.create(subject=subject, ca1_marks=5, ca2_marks=5, home_work_marks=5,
                                  activity_marks=5, exam_marks=40, **common)
            MidTermResult.objects.create(subject=subject, score=15, achievement='Good', **common)
            EYFSAssessment.objects.create(skill=skill, rating='S', **common)

    def _download(self, url_name):
        url = reverse(url_name, args=[self.session.pk, self.term.pk, self.cls.pk])
        rendered = []

        def fake_html(string, base_url):
            rendered.append(string)
            # One fake page per student section, carrying its id="student-<pk>" anchor.
            pages = [mock.Mock(anchors={a: (0, 0)}) for a in re.findall(r'id="(student-\d+)"', string)]
            document = mock.Mock(pages=pages)
            document.copy.side_effect = lambda subset: mock.Mock(
                write_pdf=mock.Mock(return_value=b'%PDF-' + next(iter(subset[0].anchors)).encode()))
            return mock.Mock(render=mock.Mock(return_value=document))

        with mock.patch('src.views.HTML', side_effect=fake_html):
            response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response['Content-Type'], 'application/zip')
        self.assertIn('.zip"', response['Content-Disposition'])
        self.assertEqual(len(rendered), 1, 'whole class must be rendered in ONE WeasyPrint run')

        archive = zipfile.ZipFile(io.BytesIO(response.content))
        names = sorted(archive.namelist())
        self.assertEqual(names, ['Pupil0_Test_GIIA_0.pdf', 'Pupil1_Test_GIIA_1.pdf', 'Pupil2_Test_GIIA_2.pdf'])
        for i, student in enumerate(Student.objects.order_by('admission_number')):
            # Each student's file holds that student's own page.
            self.assertEqual(archive.read(f'Pupil{i}_Test_GIIA_{i}.pdf'), f'%PDF-student-{student.pk}'.encode())
        return response, rendered[0]

    def test_end_of_term_download_all(self):
        response, _ = self._download('download_all_results_pdf')
        self.assertIn('KG_Boys_A_First_Term_2026_2027_Results.zip', response['Content-Disposition'])

    def test_eyfs_download_all(self):
        response, rendered = self._download('download_all_eyfs_pdf')
        self.assertIn('EYFS.zip', response['Content-Disposition'])
        self.assertEqual(rendered.count('EYFS REPORT SHEET'), 3)
        self.assertNotIn('bootstrap.min.css', rendered)  # skipped in PDFs for speed

    def test_midterm_download_all(self):
        response, _ = self._download('download_all_midterm_results_pdf')
        self.assertIn('MidTerm.zip', response['Content-Disposition'])
