# Generated manually for stage transition and manufacturing request models

import django.core.validators
import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('contracts', '0042_alter_contract_location'),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name='StageTransitionRequest',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('created_at', models.DateTimeField(auto_now_add=True, verbose_name='created at')),
                ('updated_at', models.DateTimeField(auto_now=True, verbose_name='updated at')),
                ('transition_type', models.CharField(
                    choices=[
                        ('stage_one', 'نقل إلى المرحلة الأولى'),
                        ('stage_two', 'نقل إلى المرحلة الثانية'),
                        ('stage_three', 'نقل إلى المرحلة الثالثة'),
                        ('stage_one_two', 'نقل إلى المرحلة الأولى + الثانية'),
                        ('stage_two_three', 'نقل إلى المرحلة الثانية + الثالثة'),
                        ('stage_one_two_three', 'نقل إلى المرحلة الأولى + الثانية + الثالثة'),
                    ],
                    max_length=30,
                    verbose_name='transition type'
                )),
                ('action', models.CharField(max_length=150, verbose_name='action')),
                ('description', models.TextField(verbose_name='description')),
                ('is_approved', models.BooleanField(
                    blank=True,
                    default=None,
                    help_text='None=pending, True=approved, False=rejected',
                    null=True,
                    verbose_name='is approved'
                )),
                ('responsed_at', models.DateTimeField(blank=True, null=True, verbose_name='responsed at')),
                ('rejection_reason', models.TextField(blank=True, verbose_name='rejection reason')),
                ('contract', models.ForeignKey(
                    on_delete=django.db.models.deletion.CASCADE,
                    related_name='stage_transition_requests',
                    to='contracts.contract',
                    verbose_name='contract'
                )),
                ('created_by', models.ForeignKey(
                    null=True,
                    on_delete=django.db.models.deletion.SET_NULL,
                    related_name='created_stage_transitions',
                    to=settings.AUTH_USER_MODEL,
                    verbose_name='created by'
                )),
                ('responsed_by', models.ForeignKey(
                    blank=True,
                    null=True,
                    on_delete=django.db.models.deletion.SET_NULL,
                    related_name='responsed_stage_transitions',
                    to=settings.AUTH_USER_MODEL,
                    verbose_name='responsed by'
                )),
            ],
            options={
                'verbose_name': 'stage transition request',
                'verbose_name_plural': 'stage transition requests',
                'db_table': 'stage_transition_requests',
                'ordering': ['-created_at'],
            },
        ),
        migrations.CreateModel(
            name='StageTransitionAttachment',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('created_at', models.DateTimeField(auto_now_add=True, verbose_name='created at')),
                ('updated_at', models.DateTimeField(auto_now=True, verbose_name='updated at')),
                ('file', models.FileField(
                    upload_to='contracts/stage_transitions/%Y/%m/',
                    validators=[
                        django.core.validators.FileExtensionValidator(['pdf', 'xlsx', 'docx', 'pptx', 'jpg', 'png'])
                    ]
                )),
                ('stage_transition_request', models.ForeignKey(
                    on_delete=django.db.models.deletion.CASCADE,
                    related_name='attachments',
                    to='contracts.stagetransitionrequest',
                    verbose_name='stage transition request'
                )),
            ],
            options={
                'verbose_name': 'stage transition attachment',
                'verbose_name_plural': 'stage transition attachments',
                'db_table': 'stage_transition_attachments',
            },
        ),
        migrations.CreateModel(
            name='ManufacturingRequest',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('created_at', models.DateTimeField(auto_now_add=True, verbose_name='created at')),
                ('updated_at', models.DateTimeField(auto_now=True, verbose_name='updated at')),
                ('action', models.CharField(max_length=150, verbose_name='action')),
                ('description', models.TextField(verbose_name='description')),
                ('is_executed', models.BooleanField(
                    blank=True,
                    default=None,
                    help_text='None=pending, True=executed, False=rejected',
                    null=True,
                    verbose_name='is executed'
                )),
                ('responsed_at', models.DateTimeField(blank=True, null=True, verbose_name='responsed at')),
                ('rejection_reason', models.TextField(blank=True, verbose_name='rejection reason')),
                ('contract', models.ForeignKey(
                    on_delete=django.db.models.deletion.CASCADE,
                    related_name='manufacturing_requests',
                    to='contracts.contract',
                    verbose_name='contract'
                )),
                ('stage_transition_request', models.ForeignKey(
                    on_delete=django.db.models.deletion.CASCADE,
                    related_name='manufacturing_requests',
                    to='contracts.stagetransitionrequest',
                    verbose_name='stage transition request'
                )),
                ('created_by', models.ForeignKey(
                    null=True,
                    on_delete=django.db.models.deletion.SET_NULL,
                    related_name='created_manufacturing_requests',
                    to=settings.AUTH_USER_MODEL,
                    verbose_name='created by'
                )),
                ('responsed_by', models.ForeignKey(
                    blank=True,
                    null=True,
                    on_delete=django.db.models.deletion.SET_NULL,
                    related_name='responsed_manufacturing_requests',
                    to=settings.AUTH_USER_MODEL,
                    verbose_name='responsed by'
                )),
            ],
            options={
                'verbose_name': 'manufacturing request',
                'verbose_name_plural': 'manufacturing requests',
                'db_table': 'manufacturing_requests',
                'ordering': ['-created_at'],
            },
        ),
        migrations.CreateModel(
            name='ManufacturingAttachment',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('created_at', models.DateTimeField(auto_now_add=True, verbose_name='created at')),
                ('updated_at', models.DateTimeField(auto_now=True, verbose_name='updated at')),
                ('file', models.FileField(
                    upload_to='contracts/manufacturing_requests/%Y/%m/',
                    validators=[
                        django.core.validators.FileExtensionValidator(['pdf', 'xlsx', 'docx', 'pptx', 'jpg', 'png'])
                    ]
                )),
                ('manufacturing_request', models.ForeignKey(
                    on_delete=django.db.models.deletion.CASCADE,
                    related_name='attachments',
                    to='contracts.manufacturingrequest',
                    verbose_name='manufacturing request'
                )),
            ],
            options={
                'verbose_name': 'manufacturing attachment',
                'verbose_name_plural': 'manufacturing attachments',
                'db_table': 'manufacturing_attachments',
            },
        ),
    ]
