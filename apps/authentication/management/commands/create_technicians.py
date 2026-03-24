"""
Management Command: create_technicians
========================================
إنشاء حسابات الفنيين

الاستخدام:
    python manage.py create_technicians
    python manage.py create_technicians --dry-run
"""

from django.core.management.base import BaseCommand
from django.db import transaction


TECHNICIANS = [
    {
        "full_name": "فني 1",
        "email": "tech1@example.com",
        "password": "change_me_123",
        "file_key": "tech-1",
    },
    {
        "full_name": "فني 2",
        "email": "tech2@example.com",
        "password": "change_me_123",
        "file_key": "tech-2",
    },
    {
        "full_name": "فني 3",
        "email": "tech3@example.com",
        "password": "change_me_123",
        "file_key": "tech-3",
    },
    {
        "full_name": "فني 4",
        "email": "tech4@example.com",
        "password": "change_me_123",
        "file_key": "tech-4",
    },
    {
        "full_name": "فني 5",
        "email": "tech5@example.com",
        "password": "change_me_123",
        "file_key": "tech-5",
    },
]


class Command(BaseCommand):
    help = "Create technician user accounts"

    def add_arguments(self, parser):
        parser.add_argument(
            "--dry-run",
            action="store_true",
            help="Show what would be created without saving",
        )

    @transaction.atomic
    def handle(self, *args, **options):
        from apps.authentication.models import User
        from apps.core.constants import UserRole

        dry_run = options["dry_run"]

        if dry_run:
            self.stdout.write(self.style.WARNING("=== DRY RUN ===\n"))

        created = 0
        skipped = 0

        for tech in TECHNICIANS:
            exists = User.objects.filter(email=tech["email"]).exists()

            if exists:
                user = User.objects.get(email=tech["email"])
                self.stdout.write(
                    f"  ⏭ {tech['full_name']} ({tech['email']}) — already exists (ID: {user.id}, file: {tech['file_key']}.xlsx)"
                )
                skipped += 1
                continue

            if dry_run:
                self.stdout.write(
                    f"  🆕 Would create: {tech['full_name']} ({tech['email']}) — file: {tech['file_key']}.xlsx"
                )
                created += 1
                continue

            user = User.objects.create_user(
                email=tech["email"],
                password=tech["password"],
                full_name=tech["full_name"],
                phone_number="",
                country="SA",
                role=UserRole.MAINTENANCE,
            )
            self.stdout.write(
                self.style.SUCCESS(
                    f"  ✅ Created: {tech['full_name']} ({tech['email']}) — ID: {user.id}, file: {tech['file_key']}.xlsx"
                )
            )
            created += 1

        self.stdout.write("")
        self.stdout.write(f"  Created: {created}")
        self.stdout.write(f"  Skipped: {skipped}")

        if dry_run:
            self.stdout.write(self.style.WARNING("\nDry run — nothing saved."))
        else:
            self.stdout.write(self.style.SUCCESS("\n✅ Done!"))
