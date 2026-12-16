from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('wallet', '0007_deferredzainpaytransfer'),
    ]

    operations = [
        migrations.AddField(
            model_name='parentaccount',
            name='deleted_at',
            field=models.DateTimeField(blank=True, null=True),
        ),
    ]
