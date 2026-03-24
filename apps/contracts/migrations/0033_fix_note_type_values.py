# Generated manually to fix legacy note_type values

from django.db import migrations


def fix_note_type_values(apps, schema_editor):
    """Fix legacy uppercase note_type values"""
    ContractNote = apps.get_model("contracts", "ContractNote")

    # Fix NORMAL -> normal
    ContractNote.objects.filter(note_type="NORMAL").update(note_type="normal")

    # Fix MANUFACTURING_REQUEST -> manufacturing_request (if any exist)
    ContractNote.objects.filter(note_type="MANUFACTURING_REQUEST").update(
        note_type="manufacturing_request"
    )


def reverse_fix(apps, schema_editor):
    """Reverse migration - not needed as this is a data fix"""
    pass


class Migration(migrations.Migration):
    dependencies = [
        ("contracts", "0032_contract_pre_maintenance_file_and_more"),
    ]

    operations = [
        migrations.RunPython(fix_note_type_values, reverse_fix),
    ]
