# Generated manually - Remove OPERATION stage

from django.db import migrations


def update_operation_contracts(apps, schema_editor):
    """
    تحديث البيانات قبل حذف مرحلة OPERATION:
    1. تحويل العقود في مرحلة OPERATION إلى STAGE_ONE
    2. حذف OPERATION phases (phase=1)
    3. تحديث أرقام الـ phases الباقية
    """
    Contract = apps.get_model('contracts', 'Contract')
    ContractPhase = apps.get_model('contracts', 'ContractPhase')

    # 1. تحديث العقود في مرحلة OPERATION إلى STAGE_ONE
    updated_contracts = Contract.objects.filter(status='operation').update(status='stage_one')
    print(f"Updated {updated_contracts} contracts from OPERATION to STAGE_ONE")

    # 2. حذف OPERATION phases (phase=1)
    deleted_phases = ContractPhase.objects.filter(phase=1).delete()
    print(f"Deleted {deleted_phases[0]} OPERATION phases")

    # 3. تحديث أرقام الـ phases الباقية
    # OPERATION=1 سيُحذف، لذا نحتاج تحديث:
    # 2→1, 3→2, 4→3, 5→4, 6→5, 7→6, 8→7, 9→8
    phase_mapping = [
        (9, 8),  # CLEARED
        (8, 7),  # MAINTENANCE
        (7, 6),  # PRE_MAINTENANCE
        (6, 5),  # STAGE_THREE
        (5, 4),  # PRE_STAGE_THREE
        (4, 3),  # STAGE_TWO
        (3, 2),  # PRE_STAGE_TWO
        (2, 1),  # STAGE_ONE
    ]

    for old_phase, new_phase in phase_mapping:
        updated = ContractPhase.objects.filter(phase=old_phase).update(phase=new_phase)
        if updated:
            print(f"Updated {updated} phases from {old_phase} to {new_phase}")


def reverse_operation_contracts(apps, schema_editor):
    """
    عكس التغييرات - تحويل STAGE_ONE إلى OPERATION
    ملاحظة: هذا لن يعيد البيانات الأصلية بدقة
    """
    Contract = apps.get_model('contracts', 'Contract')
    ContractPhase = apps.get_model('contracts', 'ContractPhase')

    # عكس أرقام الـ phases
    phase_mapping = [
        (1, 2),  # STAGE_ONE
        (2, 3),  # PRE_STAGE_TWO
        (3, 4),  # STAGE_TWO
        (4, 5),  # PRE_STAGE_THREE
        (5, 6),  # STAGE_THREE
        (6, 7),  # PRE_MAINTENANCE
        (7, 8),  # MAINTENANCE
        (8, 9),  # CLEARED
    ]

    for old_phase, new_phase in phase_mapping:
        ContractPhase.objects.filter(phase=old_phase).update(phase=new_phase)


class Migration(migrations.Migration):

    dependencies = [
        ('contracts', '0045_alter_manufacturingattachment_created_at_and_more'),
    ]

    operations = [
        migrations.RunPython(update_operation_contracts, reverse_operation_contracts),
    ]
