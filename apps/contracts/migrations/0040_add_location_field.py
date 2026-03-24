# Generated manually

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('contracts', '0039_contractvaluechangelog'),
    ]

    operations = [
        migrations.AddField(
            model_name='contract',
            name='location',
            field=models.URLField(
                blank=True,
                help_text='Location URL (e.g., Google Maps link)',
                null=True,
                verbose_name='location',
            ),
        ),
    ]
