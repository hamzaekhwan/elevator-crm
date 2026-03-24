"""
خدمة إدارة الزيارات المجدولة - إكمال الزيارات وإعادة جدولة الزيارات المتبقية
"""

from dateutil.relativedelta import relativedelta
from django.db import transaction
from django.utils import timezone
from datetime import timedelta
from apps.contracts.models import MaintenanceContract, ScheduleVisit


class ScheduleVisitService:
    """
    خدمة إدارة الزيارات المجدولة

    عند إكمال زيارة:
    1. يتم البحث عن أقدم زيارة غير مكتملة
    2. يتم تسجيلها كمكتملة بتاريخ اليوم
    3. يتم إزاحة جميع الزيارات المتبقية بناءً على تاريخ الإكمال

    مثال:
    - عقد بزيارة كل شهر
    - الزيارات: 01/01, 01/02, 01/03, 01/04, ...
    - الفني أكمل الزيارة الأولى بتاريخ 15/01 (متأخر 15 يوم)
    - النتيجة: الزيارة 1 مكتملة (15/01)
    - الزيارات المتبقية تُزاح: 15/02, 15/03, 15/04, ...
    """

    @classmethod
    @transaction.atomic
    def complete_visit_and_reschedule(
        cls,
        maintenance_contract: MaintenanceContract,
        completion_date=None,
        technician=None,
    ) -> ScheduleVisit | None:
        """
        إكمال أقدم زيارة غير مكتملة وإعادة جدولة الزيارات المتبقية.

        Args:
            maintenance_contract: عقد الصيانة
            completion_date: تاريخ الإكمال (افتراضي: اليوم)
            technician: الفني المنفذ

        Returns:
            الزيارة المكتملة أو None إذا لم توجد زيارات غير مكتملة
        """
        if completion_date is None:
            completion_date = timezone.now().date()

        # ✅ 1. البحث عن أقدم زيارة غير مكتملة
        current_visit = (
            maintenance_contract.schedule_visits.filter(completion_date__isnull=True)
            .order_by("visit_date")
            .first()
        )

        if not current_visit:
            return None

        # ✅ 2. تسجيل الإكمال
        current_visit.completion_date = completion_date
        if technician:
            current_visit.maintenance = technician
        current_visit.save(
            update_fields=["completion_date", "maintenance", "updated_at"]
        )

        # ✅ 3. إعادة جدولة الزيارات المتبقية
        cls._reschedule_remaining_visits(
            maintenance_contract=maintenance_contract,
            last_completion_date=completion_date,
        )

        return current_visit

    @classmethod
    def _reschedule_remaining_visits(
        cls,
        maintenance_contract: MaintenanceContract,
        last_completion_date,
    ) -> None:
        """
        إعادة جدولة الزيارات المتبقية (غير المكتملة) بناءً على تاريخ آخر إكمال.

        الزيارة التالية = تاريخ الإكمال + تكرار الزيارات (بالأشهر)
        والزيارات بعدها تتسلسل.

        Args:
            maintenance_contract: عقد الصيانة
            last_completion_date: تاريخ آخر زيارة مكتملة
        """
        remaining_visits = maintenance_contract.schedule_visits.filter(
            completion_date__isnull=True
        ).order_by("visit_date")

        if not remaining_visits.exists():
            return

        frequency_months = maintenance_contract.visit_frequency_months
        next_date = last_completion_date + timedelta(days=frequency_months * 30)

        # ✅ تحديث كل زيارة متبقية بالتسلسل
        visits_to_update = []
        for visit in remaining_visits:
            visit.visit_date = next_date
            visits_to_update.append(visit)
            next_date += timedelta(days=frequency_months * 30)

        # ✅ تحديث دفعة واحدة
        if visits_to_update:
            ScheduleVisit.objects.bulk_update(visits_to_update, ["visit_date"])
