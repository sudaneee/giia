from django.db import migrations

# Term 1 EYFS curriculum, taken from the school's "Kindergarten Term 1
# Report Sheet" template. Term 2/3 skill lists are added later via the
# admin - this migration only seeds what we have.
AREAS = [
    ("QUR'AN", 1, [
        "Surah Al-Fatihah",
        "Surah An-Nas",
        "Surah Al-Falaq",
        "Muraja'ah: Al-Fatihah to An-Nasr",
        "Surah Al-Ikhlas",
        "Surah Al-Masad",
        "Surah An-Nasr",
        "Huruf: أ ب ت ث ج",
    ]),
    ("ENGLISH", 2, [
        "Settling in",
        "Listening skills",
        "Naming objects and people",
        "Naming actions",
        "Greetings and politeness",
        "Colours, counting and consolidation",
    ]),
    ("MATHEMATICS", 3, [
        "Counting to three",
        "Counting to five",
        "Counting sounds and actions",
        "Recognising numerals",
        "Writing numerals",
        "Comparing groups",
    ]),
    ("ARABIC", 4, [
        "التحية العربية",
        "استعمال التحية",
        "العدّ بالعربية",
        "العدّ في الأناشيد",
        "امتثال الأوامر",
        "تثبيت ومراجعة",
    ]),
    ("UNDERSTANDING THE WORLD", 5, [
        "Living things around us",
        "Plants around us",
        "Caring for living things",
        "Alive or not alive",
        "Technology and design",
        "What living things need",
    ]),
    ("SOCIAL HABITS", 6, [
        "Me",
        "My family",
        "My home",
        "My teacher",
        "School helpers",
        "Our class rule",
    ]),
    ("DIGITAL AWARENESS", 7, [
        "Listening and doing",
        "Ordering actions",
        "Giving instructions",
        "Directional language",
        "Direction games",
        "Robot partner game",
    ]),
]


def seed_term1(apps, schema_editor):
    EYFSSkillArea = apps.get_model('src', 'EYFSSkillArea')
    EYFSSkill = apps.get_model('src', 'EYFSSkill')

    for area_name, area_order, skills in AREAS:
        area, _ = EYFSSkillArea.objects.get_or_create(
            name=area_name, defaults={'order': area_order}
        )
        for skill_order, skill_name in enumerate(skills, start=1):
            EYFSSkill.objects.get_or_create(
                area=area, name=skill_name, term_number=1,
                defaults={'order': skill_order},
            )


def unseed_term1(apps, schema_editor):
    EYFSSkillArea = apps.get_model('src', 'EYFSSkillArea')
    EYFSSkill = apps.get_model('src', 'EYFSSkill')
    area_names = [name for name, _, _ in AREAS]
    EYFSSkill.objects.filter(term_number=1, area__name__in=area_names).delete()
    EYFSSkillArea.objects.filter(name__in=area_names, skills__isnull=True).delete()


class Migration(migrations.Migration):

    dependencies = [
        ('src', '0046_eyfsskillarea_eyfsskill_eyfsreportcomment_and_more'),
    ]

    operations = [
        migrations.RunPython(seed_term1, unseed_term1),
    ]
