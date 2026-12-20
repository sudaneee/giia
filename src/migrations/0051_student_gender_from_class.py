import re

from django.db import migrations

# One-off clean-up: the Edit Student form's "Female" option submitted "Male",
# so many girls were saved as Male, and Excel uploads left MALE/FEMALE in
# capitals (the report comments only matched "Male"). Gender now follows the
# class: BOYS -> Male, GIRLS -> Female (enforced going forward in Student.save).
BOYS = re.compile(r'\bBOYS?\b', re.IGNORECASE)
GIRLS = re.compile(r'\bGIRLS?\b', re.IGNORECASE)


def normalize(value):
    cleaned = (value or '').strip().lower()
    if cleaned in ('m', 'male', 'boy'):
        return 'Male'
    if cleaned in ('f', 'female', 'girl'):
        return 'Female'
    return (value or '').strip() or None


def fix_genders(apps, schema_editor):
    Student = apps.get_model('src', 'Student')
    for student in Student.objects.select_related('enrolled_class').iterator():
        name = student.enrolled_class.name if student.enrolled_class else ''
        if BOYS.search(name):
            gender = 'Male'
        elif GIRLS.search(name):
            gender = 'Female'
        else:
            gender = normalize(student.gender)
        if gender != student.gender:
            Student.objects.filter(pk=student.pk).update(gender=gender)


class Migration(migrations.Migration):

    dependencies = [
        ('src', '0050_reception_arabic_curriculum'),
    ]

    operations = [
        migrations.RunPython(fix_genders, migrations.RunPython.noop),
    ]
