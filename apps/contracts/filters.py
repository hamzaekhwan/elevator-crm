from django.apps import apps
from django_filters import rest_framework as filters

from apps.contracts.models import (
    Contract,
    ContractNote,
    ContractStatus,
    MaintenanceContract,
    MaintenanceVisit,
    ManufacturingRequest,
    StageTransitionRequest,
)
from django.db.models import Case, When, Value, IntegerField, Q


class ContractFilter(filters.FilterSet):
    sales_rep = filters.NumberFilter(method="filter_by_sales_rep")
    creating_date = filters.DateFromToRangeFilter()
    city = filters.CharFilter(lookup_expr="icontains", label="city")
    region = filters.CharFilter(lookup_expr="icontains", label="region")

    class Meta:
        model = Contract
        fields = ["status", "sales_rep", "creating_date", "city", "region"]

    def filter_by_sales_rep(self, queryset, name, value):
        return queryset.filter(client__sales_rep__id=value)


class MaintenanceContractFilter(filters.FilterSet):
    start_date = filters.DateFromToRangeFilter(label="start_date")
    end_date = filters.DateFromToRangeFilter(label="end_date")
    is_important = filters.BooleanFilter(label="is_important")
    is_active = filters.BooleanFilter(label="is_active")
    city = filters.CharFilter(field_name="city", lookup_expr="icontains", label="city")
    # ✅ تغيير: يستخدم حقل region المباشر على MaintenanceContract
    region = filters.BaseInFilter(field_name="region", lookup_expr="in", label="region")
    # ✅ جديد: فلتر بالحي
    district = filters.BaseInFilter(
        field_name="district_id", lookup_expr="in", label="district"
    )
    visit_date = filters.DateFromToRangeFilter(
        field_name="schedule_visits__visit_date",
        label="visit_date",
        method="filter_by_visit_date",
    )

    class Meta:
        model = MaintenanceContract
        fields = [
            "maintenance_type",
            "start_date",
            "end_date",
            "is_important",
            "is_active",
            "city",
            "region",
            "district",
            "visit_date",
        ]

    def filter_by_visit_date(self, queryset, name, value):
        """Filter contracts that have incomplete scheduled visits within the date range."""
        base_filter = {"schedule_visits__completion_date__isnull": True}

        if value.start and value.stop:
            return queryset.filter(
                **base_filter,
                schedule_visits__visit_date__gte=value.start,
                schedule_visits__visit_date__lte=value.stop,
            ).distinct()
        if value.start:
            return queryset.filter(
                **base_filter,
                schedule_visits__visit_date__gte=value.start,
            ).distinct()
        if value.stop:
            return queryset.filter(
                **base_filter,
                schedule_visits__visit_date__lte=value.stop,
            ).distinct()
        return queryset


class MaintenanceVisitFilter(filters.FilterSet):
    maintenance = filters.NumberFilter(
        label="maintenance", method="filter_by_maintenance"
    )
    visit_date = filters.DateFromToRangeFilter(label="visit_date")

    class Meta:
        model = MaintenanceVisit
        fields = ["visit_date", "visit_type", "maintenance"]

    def filter_by_maintenance(self, queryset, name, value):
        return queryset.filter(maintenance=value)


# في filters_maintenance.py أو filters.py

from rest_framework.filters import SearchFilter


class MaintenanceUserSearchFilter(SearchFilter):
    def filter_queryset(self, request, queryset, view):
        search = request.query_params.get(self.search_param, "").strip()

        if not search:
            return queryset

        cleaned = search.replace("+", "").replace("-", "").replace(" ", "")

        # أرقام وأقل من 5 → بحث بدون تلفونات
        if cleaned.isdigit() and len(cleaned) < 5:
            queryset = queryset.filter(
                Q(subscription_no__icontains=search)
                | Q(contracts__client_name__icontains=search)
                | Q(contracts__region__icontains=search)
                | Q(contracts__address__icontains=search)
                | Q(contracts__elevator__elevator_no__icontains=search)
            ).distinct()
        else:
            # بحث بكل الحقول
            queryset = queryset.filter(
                Q(subscription_no__icontains=search)
                | Q(contracts__client_name__icontains=search)
                | Q(contracts__client_phone__icontains=search)
                | Q(contracts__region__icontains=search)
                | Q(contracts__address__icontains=search)
                | Q(contracts__alternative_phone_1__icontains=search)
                | Q(contracts__alternative_phone_2__icontains=search)
                | Q(contracts__elevator__elevator_no__icontains=search)
            ).distinct()

        # ترتيب بأولوية رقم الاشتراك
        queryset = queryset.annotate(
            search_priority=Case(
                When(subscription_no__exact=search, then=Value(0)),
                When(subscription_no__startswith=search, then=Value(1)),
                When(subscription_no__icontains=search, then=Value(2)),
                default=Value(3),
                output_field=IntegerField(),
            )
        ).order_by("search_priority")

        return queryset


class MaintenanceSearchFilter(SearchFilter):
    def filter_queryset(self, request, queryset, view):
        search = request.query_params.get(self.search_param, "").strip()

        if not search:
            return queryset

        cleaned = search.replace("+", "").replace("-", "").replace(" ", "")

        if cleaned.isdigit() and len(cleaned) < 5:
            queryset = queryset.filter(
                Q(subscription__subscription_no__icontains=search)
                | Q(contract__contract_number__icontains=search)
                | Q(client_name__icontains=search)
                | Q(region__icontains=search)
                | Q(address__icontains=search)
                | Q(elevator__elevator_no__icontains=search)
            ).distinct()
        else:
            queryset = queryset.filter(
                Q(subscription__subscription_no__icontains=search)
                | Q(contract__contract_number__icontains=search)
                | Q(client_name__icontains=search)
                | Q(client_phone__icontains=search)
                | Q(region__icontains=search)
                | Q(address__icontains=search)
                | Q(alternative_phone_1__icontains=search)
                | Q(alternative_phone_2__icontains=search)
                | Q(elevator__elevator_no__icontains=search)
            ).distinct()

        queryset = queryset.annotate(
            search_priority=Case(
                When(subscription__subscription_no__exact=search, then=Value(0)),
                When(subscription__subscription_no__startswith=search, then=Value(1)),
                When(subscription__subscription_no__icontains=search, then=Value(2)),
                default=Value(3),
                output_field=IntegerField(),
            )
        ).order_by("search_priority")

        return queryset


class CostCenterFilter(filters.FilterSet):
    branch = filters.NumberFilter("client__sales_rep__branch")
    status = filters.ChoiceFilter(
        choices=[
            (ContractStatus.STAGE_ONE.value, ContractStatus.STAGE_ONE.label),
            (ContractStatus.STAGE_TWO.value, ContractStatus.STAGE_TWO.label),
            (ContractStatus.STAGE_THREE.value, ContractStatus.STAGE_THREE.label),
            (ContractStatus.CLEARED.value, ContractStatus.CLEARED.label),
        ]
    )

    class Meta:
        model = Contract
        fields = ["branch", "status"]


Transaction = apps.get_model("inventory", "Transaction")


class ExchangeTransactionContractFilter(filters.FilterSet):
    date = filters.DateFromToRangeFilter()

    class Meta:
        model = Transaction
        fields = ["date"]


class ContractNoteFilter(filters.FilterSet):
    """Filter للملاحظات العامة على العقود"""

    branch = filters.NumberFilter(method="filter_by_branch")
    is_approved = filters.CharFilter(method="filter_is_approved")
    is_executed = filters.BooleanFilter(field_name="is_executed")

    class Meta:
        model = ContractNote
        fields = ["branch", "is_approved", "is_executed"]

    def filter_by_branch(self, queryset, name, value):
        """Filter notes by branch through contract -> client -> sales_rep -> branch"""
        return queryset.filter(contract__client__sales_rep__branch__id=value)

    def filter_is_approved(self, queryset, name, value):
        """
        Filter notes by approval status.
        Accepts: 'true', 'false', or 'null'
        """
        if value.lower() == "true":
            return queryset.filter(is_approved=True)
        elif value.lower() == "false":
            return queryset.filter(is_approved=False)
        elif value.lower() == "null":
            return queryset.filter(is_approved__isnull=True)
        return queryset


class PreMaintenanceContractFilter(filters.FilterSet):
    """Filter for contracts in PRE_MAINTENANCE stage"""

    branch = filters.NumberFilter(method="filter_by_branch")

    class Meta:
        model = Contract
        fields = ["branch"]

    def filter_by_branch(self, queryset, name, value):
        """Filter contracts by branch through client -> sales_rep -> branch"""
        return queryset.filter(client__sales_rep__branch__id=value)


class StageContractFilter(filters.FilterSet):
    """
    Filter للعقود في المراحل:
    - Pre-Stage Two (ما قبل المرحلة الثانية)
    - Pre-Stage Three (ما قبل المرحلة الثالثة)
    - Pre-Maintenance (ما قبل الصيانة)
    """

    status = filters.ChoiceFilter(
        choices=[
            (ContractStatus.PRE_STAGE_TWO.value, ContractStatus.PRE_STAGE_TWO.label),
            (
                ContractStatus.PRE_STAGE_THREE.value,
                ContractStatus.PRE_STAGE_THREE.label,
            ),
            (
                ContractStatus.PRE_MAINTENANCE.value,
                ContractStatus.PRE_MAINTENANCE.label,
            ),
        ]
    )
    branch = filters.NumberFilter(method="filter_by_branch")
    sales_rep = filters.NumberFilter(method="filter_by_sales_rep")
    creating_date = filters.DateFromToRangeFilter()
    city = filters.CharFilter(lookup_expr="icontains", label="city")
    region = filters.CharFilter(lookup_expr="icontains", label="region")

    class Meta:
        model = Contract
        fields = [
            "status",
            "branch",
            "sales_rep",
            "creating_date",
            "city",
            "region",
        ]

    def filter_by_branch(self, queryset, name, value):
        """Filter contracts by branch through client -> sales_rep -> branch"""
        return queryset.filter(client__sales_rep__branch__id=value)

    def filter_by_sales_rep(self, queryset, name, value):
        """Filter contracts by sales rep"""
        return queryset.filter(client__sales_rep__id=value)


class StageTransitionRequestFilter(filters.FilterSet):
    """
    Filter لطلبات النقل المرحلي

    Filters:
    - transition_type: نوع المرحلة
    - is_approved: true/false/null
    - created_at: تاريخ إنشاء الطلب
    - branch: ID الفرع
    - sales_rep: ID المندوب
    - creating_date: تاريخ إنشاء العقد
    - city: المدينة
    - region: الحي
    """

    transition_type = filters.CharFilter(
        field_name="transition_type", lookup_expr="exact"
    )
    is_approved = filters.CharFilter(method="filter_is_approved")
    created_at = filters.DateFromToRangeFilter(field_name="created_at")
    branch = filters.NumberFilter(method="filter_by_branch")
    sales_rep = filters.NumberFilter(method="filter_by_sales_rep")
    creating_date = filters.DateFromToRangeFilter(field_name="contract__creating_date")
    city = filters.CharFilter(
        field_name="contract__client__city", lookup_expr="icontains"
    )
    region = filters.CharFilter(
        field_name="contract__client__region", lookup_expr="icontains"
    )

    class Meta:
        model = StageTransitionRequest
        fields = [
            "transition_type",
            "is_approved",
            "created_at",
            "branch",
            "sales_rep",
            "creating_date",
            "city",
            "region",
        ]

    def filter_is_approved(self, queryset, name, value):
        """
        Filter by approval status.
        Accepts: 'true', 'false', or 'null'
        """
        if value.lower() == "true":
            return queryset.filter(is_approved=True)
        elif value.lower() == "false":
            return queryset.filter(is_approved=False)
        elif value.lower() == "null":
            return queryset.filter(is_approved__isnull=True)
        return queryset

    def filter_by_branch(self, queryset, name, value):
        """Filter by branch through contract -> client -> sales_rep -> branch"""
        return queryset.filter(contract__client__sales_rep__branch__id=value)

    def filter_by_sales_rep(self, queryset, name, value):
        """Filter by sales rep through contract -> client -> sales_rep"""
        return queryset.filter(contract__client__sales_rep__id=value)


class ManufacturingRequestFilter(filters.FilterSet):
    """
    Filter لطلبات التصنيع

    Filters:
    - is_approved: true/false/null (القبول)
    - is_rejected: true/false/null (الرفض)
    - is_executed: true/false/null (التنفيذ)
    - branch: ID الفرع
    - sales_rep: ID المندوب  ← ✅ جديد
    - transition_type: نوع المرحلة
    - created_at: تاريخ الإنشاء
    - responsed_at: تاريخ الرد
    """

    is_approved = filters.CharFilter(method="filter_boolean_field")
    is_rejected = filters.CharFilter(method="filter_boolean_field")
    is_executed = filters.CharFilter(method="filter_boolean_field")
    created_at = filters.DateFromToRangeFilter(field_name="created_at")
    responsed_at = filters.DateFromToRangeFilter(field_name="responsed_at")
    branch = filters.NumberFilter(method="filter_by_branch")
    sales_rep = filters.NumberFilter(method="filter_by_sales_rep")  # ✅ أضف هذا
    transition_type = filters.CharFilter(
        field_name="stage_transition_request__transition_type", lookup_expr="exact"
    )

    class Meta:
        model = ManufacturingRequest
        fields = [
            "is_approved",
            "is_rejected",
            "is_executed",
            "created_at",
            "responsed_at",
            "branch",
            "sales_rep",  # ✅ أضف هذا
            "transition_type",
        ]

    def filter_boolean_field(self, queryset, name, value):
        """
        Generic filter for boolean fields.
        Accepts: 'true', 'false', or 'null'
        """
        if value.lower() == "true":
            return queryset.filter(**{name: True})
        elif value.lower() == "false":
            return queryset.filter(**{name: False})
        elif value.lower() == "null":
            return queryset.filter(**{f"{name}__isnull": True})
        return queryset

    def filter_by_branch(self, queryset, name, value):
        """Filter by branch through contract -> client -> sales_rep -> branch"""
        return queryset.filter(contract__client__sales_rep__branch__id=value)

    # ✅ أضف هذه الدالة
    def filter_by_sales_rep(self, queryset, name, value):
        """Filter by sales rep through contract -> client -> sales_rep"""
        return queryset.filter(contract__client__sales_rep__id=value)


class ElevatorMaintenanceTransferRequestFilter(filters.FilterSet):
    """Filter لطلبات نقل المصاعد للصيانة"""

    is_approved = filters.CharFilter(method="filter_is_approved")
    created_at = filters.DateFromToRangeFilter(field_name="created_at")
    branch = filters.NumberFilter(method="filter_by_branch")
    sales_rep = filters.NumberFilter(method="filter_by_sales_rep")

    class Meta:
        from apps.contracts.models import ElevatorMaintenanceTransferRequest

        model = ElevatorMaintenanceTransferRequest
        fields = ["is_approved", "created_at", "branch", "sales_rep"]

    def filter_is_approved(self, queryset, name, value):
        if value.lower() == "true":
            return queryset.filter(is_approved=True)
        elif value.lower() == "false":
            return queryset.filter(is_approved=False)
        elif value.lower() == "null":
            return queryset.filter(is_approved__isnull=True)
        return queryset

    def filter_by_branch(self, queryset, name, value):
        return queryset.filter(contract__client__sales_rep__branch__id=value)

    def filter_by_sales_rep(self, queryset, name, value):
        return queryset.filter(contract__client__sales_rep__id=value)
