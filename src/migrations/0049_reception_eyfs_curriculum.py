from django.db import migrations

# The original Term 1 seed (migration 0047) was shared by Kindergarten and
# Reception. The school's actual Reception curriculum is different, so this
# migration tags the existing areas as Kindergarten-only and adds Reception's
# own Term 1 curriculum, taken from the school's "Reception Topics" document.
KINDERGARTEN_AREA_NAMES = [
    "QUR'AN", "ENGLISH", "MATHEMATICS", "ARABIC",
    "UNDERSTANDING THE WORLD", "SOCIAL HABITS", "DIGITAL AWARENESS",
]

RECEPTION_AREAS = [
    ("Science", 1, [
        "Living and non-living things",
        "Looking inside a seed",
        "Planting and growing",
        "From seedling to plant",
        "Technology and Design",
        "Eggs and Life cycles",
    ]),
    ("Social Studies", 2, [
        "All about myself",
        "My home",
        "Differences between home and school",
        "My neighbors",
        "When I was a baby",
        "Long ago and today",
        "Objects in the museum",
    ]),
    ("Qur'an", 3, [
        "Suratul Takaathur",
        "Suratul qaria'ah",
        "Suratul 'adiyaat",
        "Suratul zalzalah",
    ]),
    ("Digital Literacy", 4, [
        "Sequencing picture card",
        "Sequencing daily tasks",
        "Retelling Sequences",
        "Spotting mistakes",
        "Fixing muddled sequences",
        "Daily routines and consolidation",
    ]),
    ("Maths", 5, [
        "Counting to ten with 1 to 1 correspondence",
        "Counting objects to 10 in any arrangements",
        "Ordering numbers to 10 on a number track",
        "Ordering sets from the fewest to the most",
        "Recognising the numerals 1-10",
        "Writing numerals 1-10",
        "Matching numerals, number name and quantities",
    ]),
    ("English", 6, [
        "Settling in",
        "Listening to stories",
        "Answering questions",
        "Show and tell",
        "Talking about home and family",
        "Conversation skills",
    ]),
]


def seed_reception(apps, schema_editor):
    EYFSSkillArea = apps.get_model('src', 'EYFSSkillArea')
    EYFSSkill = apps.get_model('src', 'EYFSSkill')

    EYFSSkillArea.objects.filter(name__in=KINDERGARTEN_AREA_NAMES).update(level='KINDERGARTEN')

    for area_name, area_order, skills in RECEPTION_AREAS:
        area, _ = EYFSSkillArea.objects.get_or_create(
            name=area_name, defaults={'order': area_order, 'level': 'RECEPTION'}
        )
        if area.level != 'RECEPTION':
            area.level = 'RECEPTION'
            area.save(update_fields=['level'])
        for skill_order, skill_name in enumerate(skills, start=1):
            EYFSSkill.objects.get_or_create(
                area=area, name=skill_name, term_number=1,
                defaults={'order': skill_order},
            )


def unseed_reception(apps, schema_editor):
    EYFSSkillArea = apps.get_model('src', 'EYFSSkillArea')
    EYFSSkill = apps.get_model('src', 'EYFSSkill')

    EYFSSkillArea.objects.filter(name__in=KINDERGARTEN_AREA_NAMES).update(level='BOTH')

    area_names = [name for name, _, _ in RECEPTION_AREAS]
    EYFSSkill.objects.filter(term_number=1, area__name__in=area_names).delete()
    EYFSSkillArea.objects.filter(name__in=area_names, skills__isnull=True).delete()


class Migration(migrations.Migration):

    dependencies = [
        ('src', '0048_eyfsskillarea_level'),
    ]

    operations = [
        migrations.RunPython(seed_reception, unseed_reception),
    ]
