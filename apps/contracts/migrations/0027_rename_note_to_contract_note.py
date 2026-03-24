# Generated manually to fix ContractAttachment foreign key

import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("contracts", "0026_add_note_type_to_contract_note"),
    ]

    operations = [
        migrations.RemoveField(
            model_name="contractattachment",
            name="note",
        ),
        migrations.AddField(
            model_name="contractattachment",
            name="contract_note",
            field=models.ForeignKey(
                on_delete=django.db.models.deletion.CASCADE,
                related_name="attachments",
                to="contracts.contractnote",
                verbose_name="contract note",
            ),
        ),
    ]
