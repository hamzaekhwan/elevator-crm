"""
خدمات الأعمال لإدارة طلبات النقل المرحلي وطلبات التصنيع
"""

from django.db import transaction
from django.utils import timezone
from rest_framework import serializers

from apps.contracts.models import (
    Contract,
    ContractStatus,
    ManufacturingAttachment,
    ManufacturingRequest,
    StageTransitionAttachment,
    StageTransitionRequest,
    TransitionType,
    MaintenanceSubscription,
)
from apps.contracts.models import ScheduleVisit
from dateutil.relativedelta import relativedelta
from datetime import timedelta


class StageTransitionService:
    """خدمة لإدارة طلبات النقل المرحلي"""

    # Map each transition type to its target stages
    TRANSITION_TARGET_STAGES = {
        TransitionType.STAGE_ONE: [ContractStatus.STAGE_ONE],
        TransitionType.STAGE_TWO: [ContractStatus.STAGE_TWO],
        TransitionType.STAGE_THREE: [ContractStatus.STAGE_THREE],
        TransitionType.STAGE_ONE_TWO: [
            ContractStatus.STAGE_ONE,
            ContractStatus.STAGE_TWO,
        ],
        TransitionType.STAGE_TWO_THREE: [
            ContractStatus.STAGE_TWO,
            ContractStatus.STAGE_THREE,
        ],
        TransitionType.STAGE_ONE_TWO_THREE: [
            ContractStatus.STAGE_ONE,
            ContractStatus.STAGE_TWO,
            ContractStatus.STAGE_THREE,
        ],
    }

    # Map each transition type to its PRE stage (if applicable)
    TRANSITION_PRE_STAGES = {
        TransitionType.STAGE_ONE: None,  # No PRE stage for Stage One
        TransitionType.STAGE_TWO: ContractStatus.PRE_STAGE_TWO,
        TransitionType.STAGE_THREE: ContractStatus.PRE_STAGE_THREE,
        TransitionType.STAGE_ONE_TWO: ContractStatus.PRE_STAGE_TWO,
        TransitionType.STAGE_TWO_THREE: ContractStatus.PRE_STAGE_THREE,
        TransitionType.STAGE_ONE_TWO_THREE: ContractStatus.PRE_STAGE_THREE,
    }

    @classmethod
    def create_transition_request(
        cls,
        contract: Contract,
        transition_type: str,
        action: str,
        description: str,
        created_by,
        attachments: list = None,
    ) -> StageTransitionRequest:
        """
        إنشاء طلب نقل مرحلي جديد

        القواعد:
        - المرحلة الأولى: اعتماد تلقائي
        - المرحلة الثانية/الثالثة: نقل إلى PRE وانتظار الموافقة
        - منع التكرار بناءً على المرحلة المستهدفة

        Args:
            attachments: قائمة ملفات المرفقات (اختياري)
        """
        if attachments is None:
            attachments = []

        # Check for duplicate based on target stages
        target_stages = cls.TRANSITION_TARGET_STAGES[transition_type]

        # Find all approved transitions for this contract
        approved_transitions = StageTransitionRequest.objects.filter(
            contract=contract, is_approved=True
        )

        # Check if any approved transition targets overlapping stages
        for approved in approved_transitions:
            approved_targets = cls.TRANSITION_TARGET_STAGES[approved.transition_type]
            # Check intersection
            if set(target_stages) & set(approved_targets):
                overlapping_stages = set(target_stages) & set(approved_targets)
                stage_labels = [str(s.label) for s in overlapping_stages]
                raise serializers.ValidationError(
                    f"طلب معتمد موجود بالفعل يستهدف المراحل: {', '.join(stage_labels)}"
                )

        with transaction.atomic():
            # Create the request
            str_request = StageTransitionRequest.objects.create(
                contract=contract,
                transition_type=transition_type,
                action=action,
                description=description,
                created_by=created_by,
            )

            # ✅ إنشاء المرفقات للطلب المرحلي أولاً
            if attachments:
                StageTransitionAttachment.objects.bulk_create(
                    [
                        StageTransitionAttachment(
                            stage_transition_request=str_request, file=att
                        )
                        for att in attachments
                    ]
                )

            # Stage One: Auto-approve
            if transition_type == TransitionType.STAGE_ONE:
                str_request.is_approved = True
                str_request.responsed_at = timezone.now()
                str_request.responsed_by = created_by  # Auto-approved by creator
                str_request.save(
                    update_fields=["is_approved", "responsed_at", "responsed_by"]
                )

                # Move contract to STAGE_ONE
                contract.transition_to_status(ContractStatus.STAGE_ONE)

                # ✅ إنشاء طلب تصنيع تلقائياً من نفس المعلومات
                mfg_request = ManufacturingRequest.objects.create(
                    contract=contract,
                    stage_transition_request=str_request,
                    action=action,
                    description=description,
                    created_by=created_by,
                )

                # ✅ نسخ الملحقات من الطلب المرحلي إلى طلب التصنيع
                for attachment in str_request.attachments.all():
                    ManufacturingAttachment.objects.create(
                        manufacturing_request=mfg_request,
                        file=attachment.file,
                    )

            else:
                # Stage Two/Three: Move to PRE stage
                pre_stage = cls.TRANSITION_PRE_STAGES[transition_type]
                contract.transition_to_status(pre_stage)

            return str_request

    @classmethod
    def approve_transition(
        cls, str_request: StageTransitionRequest, responsed_by
    ) -> None:
        """اعتماد طلب النقل المرحلي"""
        if str_request.is_approved is not None:
            raise serializers.ValidationError("هذا الطلب تمت معالجته بالفعل")

        with transaction.atomic():
            str_request.is_approved = True
            str_request.responsed_at = timezone.now()
            str_request.responsed_by = responsed_by
            str_request.is_read_by_sales_rep = False  # ✅ أضف هذا السطر
            str_request.save(
                update_fields=[
                    "is_approved",
                    "responsed_at",
                    "responsed_by",
                    "is_read_by_sales_rep",
                ]
            )

            # Move to target stage (highest stage in the transition)
            target_stages = cls.TRANSITION_TARGET_STAGES[str_request.transition_type]
            final_stage = target_stages[-1]  # Highest stage
            str_request.contract.transition_to_status(final_stage)

            # ✅ إنشاء طلب تصنيع تلقائياً من نفس المعلومات
            mfg_request = ManufacturingRequest.objects.create(
                contract=str_request.contract,
                stage_transition_request=str_request,
                action=str_request.action,
                description=str_request.description,
                created_by=str_request.created_by,
            )

            # ✅ نسخ الملحقات من الطلب المرحلي إلى طلب التصنيع
            for attachment in str_request.attachments.all():
                ManufacturingAttachment.objects.create(
                    manufacturing_request=mfg_request,
                    file=attachment.file,
                )


    @classmethod
    def reject_transition(
        cls, str_request: StageTransitionRequest, rejection_reason: str, responsed_by
    ) -> None:
        """رفض طلب النقل المرحلي"""
        if str_request.is_approved is not None:
            raise serializers.ValidationError("هذا الطلب تمت معالجته بالفعل")

        with transaction.atomic():
            str_request.is_approved = False
            str_request.rejection_reason = rejection_reason
            str_request.responsed_at = timezone.now()
            str_request.responsed_by = responsed_by
            str_request.is_read_by_sales_rep = False
            str_request.save(
                update_fields=[
                    "is_approved",
                    "rejection_reason",
                    "responsed_at",
                    "responsed_by",
                    "is_read_by_sales_rep",
                ]
            )

            # Return to previous approved stage
            contract = str_request.contract
            previous_stage = cls._get_previous_approved_stage(contract)

            # Sync ContractPhase - delete phases higher than the previous stage
            cls._sync_contract_phases_on_rejection(contract, previous_stage)

            # Update contract status (without triggering phase creation signal)
            contract.status = previous_stage
            contract.save(update_fields=["status"])


    @classmethod
    def _sync_contract_phases_on_rejection(
        cls, contract: Contract, previous_stage: str
    ) -> None:
        """مزامنة مراحل العقد عند رفض طلب النقل - حذف المراحل الأعلى من المرحلة السابقة"""
        from apps.contracts.models import ContractPhase

        # Build phase map: status -> phase index
        PHASES_MAP = {status: idx for idx, status in enumerate(ContractStatus.values)}
        previous_phase_idx = PHASES_MAP.get(previous_stage, 0)

        # Delete phases higher than the previous stage
        ContractPhase.objects.filter(
            contract=contract,
            phase__gt=previous_phase_idx,
        ).delete()

    @classmethod
    def _get_previous_approved_stage(cls, contract: Contract) -> str:
        """الحصول على آخر مرحلة معتمدة للعقد"""
        last_approved = (
            StageTransitionRequest.objects.filter(contract=contract, is_approved=True)
            .order_by("-responsed_at")
            .first()
        )

        if not last_approved:
            return ContractStatus.PENDING  # Fallback - no approved transitions

        target_stages = cls.TRANSITION_TARGET_STAGES[last_approved.transition_type]
        return target_stages[-1]  # Return highest approved stage


class ManufacturingRequestService:
    """
    خدمة لإدارة طلبات التصنيع

    Flow:
    1. إنشاء الطلب → is_approved=None, is_rejected=None, is_executed=None (قيد الانتظار)
    2. قبول الطلب → is_approved=True
    3. رفض الطلب → is_rejected=True
    4. تنفيذ الطلب (بعد القبول فقط) → is_executed=True
    """

    @classmethod
    def create_from_user_input(
        cls,
        stage_transition_request: StageTransitionRequest,
        action: str,
        description: str,
        created_by,
    ) -> ManufacturingRequest:
        """
        إنشاء طلب تصنيع جديد من طلب مرحلي معتمد
        يتطلب إدخال بيانات جديدة من المستخدم
        """
        if not stage_transition_request.is_approved:
            raise serializers.ValidationError(
                "يمكن إنشاء طلبات التصنيع فقط من الطلبات المرحلية المعتمدة"
            )

        mfg_request = ManufacturingRequest.objects.create(
            contract=stage_transition_request.contract,
            stage_transition_request=stage_transition_request,
            action=action,
            description=description,
            created_by=created_by,
            # Initial state: pending approval
            is_approved=None,
            is_rejected=None,
            is_executed=None,
        )

        return mfg_request

    @classmethod
    def approve_request(cls, mfg_request: ManufacturingRequest, responsed_by) -> None:
        """
        قبول طلب التصنيع
        بعد القبول يمكن تنفيذ الطلب
        """
        if mfg_request.is_approved is not None:
            raise serializers.ValidationError("هذا الطلب تمت معالجته بالفعل")

        if mfg_request.is_rejected:
            raise serializers.ValidationError("لا يمكن قبول طلب مرفوض")

        mfg_request.is_approved = True
        mfg_request.is_rejected = False
        mfg_request.responsed_at = timezone.now()
        mfg_request.responsed_by = responsed_by
        mfg_request.is_read_by_sales_rep = False  # ✅ أضف هذا السطر
        mfg_request.save(
            update_fields=[
                "is_approved",
                "is_rejected",
                "responsed_at",
                "responsed_by",
                "is_read_by_sales_rep",
            ]
        )

    @classmethod
    def reject_request(
        cls, mfg_request: ManufacturingRequest, rejection_reason: str, responsed_by
    ) -> None:
        """
        رفض طلب التصنيع
        ملاحظة: لا يلغي اعتماد الطلب المرحلي
        """
        if mfg_request.is_rejected:
            raise serializers.ValidationError("هذا الطلب مرفوض بالفعل")

        if mfg_request.is_executed:
            raise serializers.ValidationError("لا يمكن رفض طلب تم تنفيذه")

        mfg_request.is_rejected = True
        mfg_request.is_approved = False
        mfg_request.rejection_reason = rejection_reason
        mfg_request.responsed_at = timezone.now()
        mfg_request.responsed_by = responsed_by
        mfg_request.is_read_by_sales_rep = False  # ✅ أضف هذا السطر
        mfg_request.save(
            update_fields=[
                "is_approved",
                "is_rejected",
                "rejection_reason",
                "responsed_at",
                "responsed_by",
                "is_read_by_sales_rep",
            ]
        )

    @classmethod
    def execute_request(cls, mfg_request: ManufacturingRequest, responsed_by) -> None:
        """
        تنفيذ طلب التصنيع
        يجب أن يكون الطلب مقبولاً أولاً
        """
        if not mfg_request.is_approved:
            raise serializers.ValidationError("يجب قبول الطلب قبل تنفيذه")

        if mfg_request.is_rejected:
            raise serializers.ValidationError("لا يمكن تنفيذ طلب مرفوض")

        if mfg_request.is_executed is not None:
            raise serializers.ValidationError("هذا الطلب تمت معالجته بالفعل")

        mfg_request.is_executed = True
        mfg_request.executed_at = timezone.now()  # ✅ أضف هذا
        mfg_request.is_read_by_sales_rep = False
        mfg_request.save(
            update_fields=[
                "is_executed",
                "is_read_by_sales_rep",
                "executed_at",  # ✅ أضف هذا
            ]
        )



class MaintenanceContractService:
    """
    خدمة لإدارة عقود الصيانة

    تشمل:
    - إنشاء طلب نقل مصعد للصيانة
    - الموافقة/الرفض على طلب النقل
    - إكمال بيانات عقد الصيانة (بواسطة مدير الصيانة)
    - إنشاء عقد صيانة خارجي (External)
    - تجديد عقد صيانة
    """

    @classmethod
    @transaction.atomic
    def create_transfer_request(
        cls,
        elevator,
        description,
        created_by,
        attachments=None,  # ← أضف هذا
    ):
        """
        إنشاء طلب نقل مصعد للصيانة

        Args:
            elevator: المصعد المراد نقله
            created_by: المستخدم الذي أنشأ الطلب (المندوب)
            attachments: قائمة الملفات المرفقة (اختياري)

        Returns:
            ElevatorMaintenanceTransferRequest
        """
        from apps.contracts.models import (
            ElevatorMaintenanceTransferRequest,
            ElevatorMaintenanceTransferAttachment,  # ← أضف هذا
        )

        # التحقق من عدم وجود طلب معلق لهذا المصعد
        existing = ElevatorMaintenanceTransferRequest.objects.filter(
            elevator=elevator,
            is_approved__isnull=True,
        ).exists()

        if existing:
            raise serializers.ValidationError("يوجد طلب معلق لهذا المصعد بالفعل")

        # التحقق من عدم وجود عقد صيانة سارٍ لهذا المصعد
        from apps.contracts.models import MaintenanceContract

        existing_contract = MaintenanceContract.objects.filter(
            elevator=elevator,
            is_active=True,
        ).exists()

        if existing_contract:
            raise serializers.ValidationError("يوجد عقد صيانة سارٍ لهذا المصعد بالفعل")

        # إنشاء الطلب
        request = ElevatorMaintenanceTransferRequest.objects.create(
            description=description,
            elevator=elevator,
            contract=elevator.contract,
            created_by=created_by,
        )

        # ← أضف هذا الجزء: حفظ المرفقات
        if attachments:
            for file in attachments:
                ElevatorMaintenanceTransferAttachment.objects.create(
                    transfer_request=request,
                    file=file,
                )

        return request

    @classmethod
    @transaction.atomic
    def approve_transfer_request(
        cls,
        transfer_request,
        responsed_by,
    ):
        """
        الموافقة على طلب نقل المصعد للصيانة

        - يُنشأ عقد صيانة فارغ (بيانات افتراضية)
        - يتحول العقد للصيانة إذا لم يكن قد تحول بالفعل

        Args:
            transfer_request: طلب النقل
            responsed_by: المستخدم الذي وافق (المحاسب)

        Returns:
            MaintenanceContract (العقد الفارغ)
        """
        from apps.contracts.models import (
            MaintenanceContract,
            MaintenanceContractSource,
            MaintenanceType,
        )
        from datetime import timedelta

        if transfer_request.is_approved is not None:
            raise serializers.ValidationError("هذا الطلب تمت معالجته بالفعل")

        # تحديث الطلب
        transfer_request.is_approved = True
        transfer_request.responsed_at = timezone.now()
        transfer_request.responsed_by = responsed_by

        # حساب التواريخ الافتراضية
        today = timezone.now().date()
        default_end_date = today + timedelta(days=730)  # سنتين

        maintenance_subscription, _ = MaintenanceSubscription.objects.get_or_create(
            subscription_no=transfer_request.contract.contract_number,
            defaults={"client": transfer_request.contract.client},
        )

        # إنشاء عقد صيانة فارغ
        maintenance_contract = MaintenanceContract.objects.create(
            subscription=maintenance_subscription,
            elevator=transfer_request.elevator,
            contract=transfer_request.contract,
            source=MaintenanceContractSource.INTERNAL,
            maintenance_type=MaintenanceType.FREE,
            value=0,
            visit_frequency_months=2,
            start_date=today,
            end_date=default_end_date,
            installation_complete_date=today,
            free_maintenance_period_end_date=default_end_date,
            # ✅ الحقول الجديدة - تُملأ من العقد الأصلي
            client_name=transfer_request.contract.client.full_name_ar,
            client_phone=str(transfer_request.contract.client.phone_number)
            if transfer_request.contract.client.phone_number
            else None,
            # region=transfer_request.contract.region,
            address=transfer_request.contract.client.address_ar,
            location=transfer_request.contract.location,
            city=transfer_request.contract.city,
        )
        from apps.contracts.services import MaintenanceContractService

        MaintenanceContractService.generate_schedule_visits(maintenance_contract)

        # ربط العقد بالطلب
        transfer_request.maintenance_contract = maintenance_contract
        transfer_request.save()

        # # تحويل العقد للصيانة (إذا لم يكن قد تحول)
        # installation_contract = transfer_request.contract
        # if installation_contract.status != ContractStatus.MAINTENANCE:
        #     installation_contract.transition_to_status(ContractStatus.MAINTENANCE)

        return maintenance_contract

    @classmethod
    @transaction.atomic
    def reject_transfer_request(cls, transfer_request, rejection_reason, responsed_by):
        """
        رفض طلب نقل المصعد للصيانة

        - إذا كان العقد في الصيانة ويوجد مصاعد أخرى في الصيانة، يبقى في الصيانة
        - إذا كان العقد في ما قبل الصيانة ولا يوجد مصاعد في الصيانة، يرجع للمرحلة الثالثة
        """
        from apps.contracts.models import MaintenanceContract, ContractStatus
        from rest_framework import serializers

        if transfer_request.is_approved is not None:
            raise serializers.ValidationError("هذا الطلب تمت معالجته بالفعل")

        transfer_request.is_approved = False
        transfer_request.rejection_reason = rejection_reason
        transfer_request.responsed_at = timezone.now()
        transfer_request.responsed_by = responsed_by
        transfer_request.save()

        # التحقق من حالة العقد
        contract = transfer_request.contract

        # عدد المصاعد التي لها عقود صيانة سارية في هذا العقد
        active_maintenance_count = MaintenanceContract.objects.filter(
            elevator__contract=contract,
            is_active=True,
        ).count()

        # إذا كان العقد في ما قبل الصيانة ولا يوجد مصاعد في الصيانة، يرجع للمرحلة الثالثة
        if (
            contract.status == ContractStatus.PRE_MAINTENANCE
            and active_maintenance_count == 0
        ):
            contract.transition_to_status(ContractStatus.STAGE_THREE)

        # إذا كان في الصيانة ويوجد مصاعد أخرى، يبقى في الصيانة (لا نفعل شيء)

    @classmethod
    @transaction.atomic
    def create_external_contract(
        cls,
        client,
        elevators_data: list,
        maintenance_data: dict,
    ) -> list:
        """
        إنشاء عقد صيانة خارجي (للمصاعد المركبة من شركات أخرى)

        Args:
            client: العميل
            elevators_data: قائمة بيانات المصاعد
                - [{ elevator_no, note (اختياري) }, ...]
            maintenance_data: بيانات الصيانة المشتركة
                - start_date: تاريخ البداية
                - end_date: تاريخ النهاية
                - value: قيمة العقد لكل مصعد
                - visit_frequency_months: تكرار الزيارات
                - maintenance_type: نوع الصيانة
                - alternative_phone_1: رقم بديل 1 (اختياري)
                - alternative_phone_2: رقم بديل 2 (اختياري)

        Returns:
            قائمة عقود الصيانة المنشأة
        """
        from apps.contracts.models import (
            MaintenanceContract,
            MaintenanceSubscription,
            MaintenanceContractSource,
            ScheduleVisit,
        )
        from apps.elevators.models import Elevator

        # إنشاء رقم الاشتراك
        subscription = MaintenanceSubscription.objects.create(
            client=client,
        )

        created_contracts = []

        for i, elevator_data in enumerate(elevators_data, start=1):
            # إنشاء المصعد (بدون عقد تركيب)
            elevator = Elevator.objects.create(
                elevator_no=f"{i}",
                note=elevator_data.get("note", ""),
                contract=None,  # لا يوجد عقد تركيب
            )

            # إنشاء عقد الصيانة
            mc = MaintenanceContract.objects.create(
                subscription=subscription,
                elevator=elevator,
                contract=None,  # عقد خارجي
                source=MaintenanceContractSource.EXTERNAL,
                maintenance_type=maintenance_data.get("maintenance_type", "paid"),
                value=maintenance_data.get("value", 0),
                visit_frequency_months=maintenance_data.get(
                    "visit_frequency_months", 1
                ),
                start_date=maintenance_data["start_date"],
                end_date=maintenance_data["end_date"],
                alternative_phone_1=maintenance_data.get("alternative_phone_1"),
                alternative_phone_2=maintenance_data.get("alternative_phone_2"),
                city=maintenance_data.get("city"),
                is_data_complete=True,
                # ✅ الحقول الجديدة - تُملأ من العميل
                client_name=client.full_name_ar,
                client_phone=str(client.phone_number) if client.phone_number else None,
                region=maintenance_data.get("region", ""),
                address=client.address_ar,
                location=client.location if hasattr(client, "location") else None,
            )

            # جدولة الزيارة الأولى
            ScheduleVisit.objects.create(
                visit_date=mc.start_date,
                visit_number=1,
                maintenance_contract=mc,
            )

            created_contracts.append(mc)

        return created_contracts

    @classmethod
    @transaction.atomic
    def renew_contract(
        cls, maintenance_contract, new_start_date, new_end_date, **kwargs
    ):
        from apps.contracts.models import ScheduleVisit
        from datetime import date

        # 1. تحديث بيانات العقد
        maintenance_contract.start_date = new_start_date
        maintenance_contract.end_date = new_end_date
        maintenance_contract.value = kwargs.get("value", maintenance_contract.value)
        maintenance_contract.maintenance_type = kwargs.get(
            "maintenance_type", maintenance_contract.maintenance_type
        )
        maintenance_contract.visit_frequency_months = kwargs.get(
            "visit_frequency_months", maintenance_contract.visit_frequency_months
        )
        maintenance_contract.save(
            update_fields=[
                "start_date",
                "end_date",
                "value",
                "maintenance_type",
                "visit_frequency_months",
                "updated_at",
            ]
        )

        # 2. جمع الأشهر التي فيها زيارات معلقة قديمة
        pending_visits = maintenance_contract.schedule_visits.filter(
            completion_date__isnull=True
        )
        occupied_months = set()
        for visit in pending_visits:
            occupied_months.add((visit.visit_date.year, visit.visit_date.month))

        # 3. تحديد يوم الزيارة من آخر زيارة معلقة
        last_pending = pending_visits.order_by("-visit_date").first()
        if last_pending:
            visit_day = last_pending.visit_date.day
        else:
            visit_day = new_start_date.day

        # 4. حساب آخر رقم زيارة موجود
        last_visit_number = (
            maintenance_contract.schedule_visits.order_by("-visit_number")
            .values_list("visit_number", flat=True)
            .first()
        ) or 0

        # 5. حساب عدد الزيارات المطلوبة للعقد الجديد
        freq = maintenance_contract.visit_frequency_months
        freq_days = freq * 30
        total_days = (new_end_date - new_start_date).days
        total_required_visits = total_days // freq_days

        # 6. إنشاء الزيارات الجديدة — تخطي الأشهر المحجوزة فقط
        visits_to_create = []
        current_date = date(new_start_date.year, new_start_date.month, visit_day)
        visit_number = last_visit_number + 1
        visits_created = 0

        while visits_created < total_required_visits:
            # حماية: لا نتجاوز حد معقول
            if current_date > new_end_date + relativedelta(years=1):
                break

            current_month = (current_date.year, current_date.month)

            if current_month not in occupied_months:
                visits_to_create.append(
                    ScheduleVisit(
                        visit_date=current_date,
                        visit_number=visit_number,
                        maintenance_contract=maintenance_contract,
                    )
                )
                visit_number += 1
                visits_created += 1

            current_date += timedelta(days=freq_days)

        if visits_to_create:
            ScheduleVisit.objects.bulk_create(visits_to_create)

        return maintenance_contract

    @classmethod
    def generate_schedule_visits(cls, maintenance_contract):
        if not maintenance_contract.start_date or not maintenance_contract.end_date:
            return []

        last_visit_number = (
            maintenance_contract.schedule_visits.order_by("-visit_number")
            .values_list("visit_number", flat=True)
            .first()
        ) or 0

        freq_days = maintenance_contract.visit_frequency_months * 30
        total_days = (
            maintenance_contract.end_date - maintenance_contract.start_date
        ).days
        total_required = total_days // freq_days  # ← 730 // 60 = 12 بالضبط

        visits = []
        current_date = maintenance_contract.start_date
        visit_number = last_visit_number + 1

        for _ in range(total_required):
            visits.append(
                ScheduleVisit(
                    visit_date=current_date,
                    visit_number=visit_number,
                    maintenance_contract=maintenance_contract,
                )
            )
            current_date += timedelta(days=freq_days)
            visit_number += 1

        if visits:
            ScheduleVisit.objects.bulk_create(visits)

        return visits
