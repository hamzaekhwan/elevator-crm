# Generated manually to remove note_type from ContractNote

from django.db import migrations


class Migration(migrations.Migration):

    dependencies = [
        ('contracts', '0043_add_stage_transition_models'),
    ]

    operations = [
        migrations.RemoveField(
            model_name='contractnote',
            name='note_type',
        ),
    ]
