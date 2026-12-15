# -*- coding: utf-8 -*-
from django.db import migrations

# Reception's "Reception Topics" document (seeded in 0049) had no Arabic
# area. Adding it here from the school's "Reception Term 1 Report Sheet"
# template, which does include one. Looked up by (name, level) rather than
# name alone, since Kindergarten already has its own "ARABIC" area (0047)
# with different skills.
ARABIC_SKILLS = [
    "التحية والسؤال",
    "حوار التحية",
    "مراجعة العدّ",
    "العدّ إلى خمسة عشر",
    "عدّ الأشياء",
    "امتثال الأوامر",
]


def seed_reception_arabic(apps, schema_editor):
    EYFSSkillArea = apps.get_model('src', 'EYFSSkillArea')
    EYFSSkill = apps.get_model('src', 'EYFSSkill')

    area, _ = EYFSSkillArea.objects.get_or_create(
        name='ARABIC', level='RECEPTION', defaults={'order': 7}
    )
    for skill_order, skill_name in enumerate(ARABIC_SKILLS, start=1):
        EYFSSkill.objects.get_or_create(
            area=area, name=skill_name, term_number=1,
            defaults={'order': skill_order},
        )


def unseed_reception_arabic(apps, schema_editor):
    EYFSSkillArea = apps.get_model('src', 'EYFSSkillArea')
    EYFSSkillArea.objects.filter(name='ARABIC', level='RECEPTION').delete()


class Migration(migrations.Migration):

    dependencies = [
        ('src', '0049_reception_eyfs_curriculum'),
    ]

    operations = [
        migrations.RunPython(seed_reception_arabic, unseed_reception_arabic),
    ]
