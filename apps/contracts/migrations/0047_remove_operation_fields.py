# Generated manually - Remove operation fields after code cleanup

from django.db import migrations


class Migration(migrations.Migration):

    dependencies = [
        ('contracts', '0046_remove_operation_stage'),
    ]

    operations = [
        migrations.RemoveField(
            model_name='contract',
            name='note_on_operation',
        ),
        migrations.RemoveField(
            model_name='contract',
            name='operation_rejection_reason',
        ),
    ]
