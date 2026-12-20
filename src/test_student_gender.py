import importlib

from django.apps import apps
from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

from .models import SchoolClass, Section, Student, gender_for_class, normalize_gender


class StudentGenderFollowsClassTests(TestCase):
    def setUp(self):
        section = Section.objects.create(name='PRIMARY')
        self.boys = SchoolClass.objects.create(name='BASIC 1 BOYS', level='B1', section=section)
        self.girls = SchoolClass.objects.create(name='BASIC 1 GIRLS', level='B1', section=section)
        self.mixed = SchoolClass.objects.create(name='Tahfeez Weekend', level='T', section=section)

    def make(self, cls, gender, adm):
        return Student.objects.create(admission_number=adm, first_name='A', last_name='B',
                                      gender=gender, enrolled_class=cls)

    def test_class_name_rule(self):
        self.assertEqual(gender_for_class(self.boys), 'Male')
        self.assertEqual(gender_for_class(self.girls), 'Female')
        self.assertIsNone(gender_for_class(self.mixed))
        self.assertIsNone(gender_for_class(None))
        self.assertEqual(gender_for_class(SchoolClass(name='Umar Ibn Khaddaab Girls')), 'Female')

    def test_normalize(self):
        for raw, expected in (('MALE', 'Male'), (' m ', 'Male'), ('FEMALE', 'Female'), ('f', 'Female'),
                              ('', None), (None, None)):
            self.assertEqual(normalize_gender(raw), expected)

    def test_save_forces_gender_from_class(self):
        self.assertEqual(self.make(self.girls, 'Male', 'G1').gender, 'Female')
        self.assertEqual(self.make(self.girls, None, 'G2').gender, 'Female')
        self.assertEqual(self.make(self.boys, 'FEMALE', 'B1').gender, 'Male')
        self.assertEqual(self.make(self.mixed, 'FEMALE', 'M1').gender, 'Female')

    def test_save_with_update_fields_still_applies_rule(self):
        s = self.make(self.boys, 'Male', 'X1')
        s.enrolled_class = self.girls
        s.save(update_fields=['enrolled_class'])
        s.refresh_from_db()
        self.assertEqual(s.gender, 'Female')

    def test_transfer_to_girls_class_updates_gender(self):
        User.objects.create_user('staff', password='pw')
        self.client.login(username='staff', password='pw')
        s = self.make(self.boys, 'Male', 'T1')
        self.client.post(reverse('transfer_students'), {
            'selected_students': [s.pk], 'target_class': self.girls.pk, 'source_class_id': self.boys.pk,
        })
        s.refresh_from_db()
        self.assertEqual(s.enrolled_class, self.girls)
        self.assertEqual(s.gender, 'Female')

    def test_data_migration_fixes_existing_rows(self):
        g = self.make(self.girls, 'Female', 'D1')
        b = self.make(self.boys, 'Male', 'D2')
        o = self.make(self.mixed, 'Male', 'D3')
        # Simulate the bad legacy data (bypassing save()).
        Student.objects.filter(pk=g.pk).update(gender='Male')
        Student.objects.filter(pk=b.pk).update(gender='FEMALE')
        Student.objects.filter(pk=o.pk).update(gender='MALE')
        migration = importlib.import_module('src.migrations.0051_student_gender_from_class')
        migration.fix_genders(apps, None)
        genders = dict(Student.objects.values_list('admission_number', 'gender'))
        self.assertEqual(genders, {'D1': 'Female', 'D2': 'Male', 'D3': 'Male'})
