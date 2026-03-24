import base64
import logging

from django.conf import settings
from django.core.mail import EmailMultiAlternatives
from django.template.loader import render_to_string
from django.utils import timezone

from apps.core.utils import run_in_thread


logger = logging.getLogger(__name__)


def send_contract_signing_email(contract, signed):
    """
    Send email notification to sales rep when contract is signed or rejected.

    Args:
        contract: The Contract instance
        signed: Boolean - True if signed, False if rejected
    """
    sales_rep = contract.client.sales_rep
    if not sales_rep or not sales_rep.email:
        return  # No sales rep or email, skip sending

    # Prepare email subject
    if signed:
        subject = f"تم توقيع العقد رقم {contract.contract_number}"
        template_name = "contracts/email/contract_signing_approved_email.html"
    else:
        subject = f"تم رفض توقيع العقد رقم {contract.contract_number}"
        template_name = "contracts/email/contract_signing_rejected_email.html"

    # Load logo
    logo_path = settings.BASE_DIR / "static/images/logo.png"
    try:
        with open(logo_path, "rb") as logo_file:
            logo_data = base64.b64encode(logo_file.read()).decode("utf-8")
            logo_base64 = f"data:image/png;base64,{logo_data}"
    except FileNotFoundError:
        logo_base64 = ""

    # Prepare context
    context = {
        "sales_rep_name": sales_rep.full_name,
        "contract_number": contract.contract_number,
        "client_name": contract.client.full_name_ar,
        "contract_value": contract.contract_value,
        "current_year": timezone.now().year,
        "logo_base64": logo_base64,
    }

    if signed:
        context["signing_date"] = timezone.now().strftime("%Y-%m-%d")
    else:
        context["rejection_date"] = timezone.now().strftime("%Y-%m-%d")
        context["rejection_reason"] = (
            contract.signing_rejection_reason or "لم يتم تحديد سبب"
        )

    # Render HTML email
    html_message = render_to_string(template_name, context)

    # Create and send email
    email = EmailMultiAlternatives(
        subject=subject,
        from_email=settings.EMAIL_HOST_USER,
        to=[sales_rep.email],
    )

    email.attach_alternative(html_message, "text/html")

    email.send()


def _send_manufacturing_request_email_worker(
    factory_manager, note, contract, client
) -> None:
    """Actual mail sender for manufacturing request (runs inside a background thread)."""

    subject = f"طلب تصنيع جديد - عقد رقم {contract.contract_number}"

    context = {
        "factory_manager": factory_manager,
        "contract_number": contract.contract_number,
        "client_name": client.full_name_ar,
        "client_phone": client.phone_number,
        "client_city": client.city,
        "created_at": note.created_at,
        "sales_rep_name": client.sales_rep.full_name
        if client.sales_rep
        else "غير محدد",
        "note_description": note.description,
        "note_action": note.action,
    }

    # Render HTML template
    html_body = render_to_string(
        "contracts/email/manufacturing_request_notification.html", context
    )

    # Plain-text fallback
    text_body = (
        f"مرحباً {factory_manager.full_name or factory_manager.email},\n\n"
        f"تم إنشاء طلب تصنيع جديد للعقد رقم {contract.contract_number}.\n"
        f"العميل: {client.full_name_ar}\n"
        f"التفاصيل: {note.description}\n"
    )

    msg = EmailMultiAlternatives(
        subject=subject,
        body=text_body,
        from_email=settings.EMAIL_HOST_USER,
        to=[factory_manager.email],
    )
    msg.attach_alternative(html_body, "text/html")

    try:
        msg.send(fail_silently=False)
        logger.info(
            "Sent manufacturing request mail to %s for contract %s",
            factory_manager.email,
            contract.pk,
        )
    except Exception:
        logger.exception("Failed to send manufacturing request mail")


def send_manufacturing_request_email(note) -> None:
    """
    DEPRECATED: This function uses the old ContractNote model.
    Use send_manufacturing_request_notification() with ManufacturingRequest instead.

    Args:
        note: ContractNote instance (legacy)
    """
    from apps.authentication.models import User
    from apps.core.constants import UserRole

    # Get contract and client
    contract = note.contract
    client = contract.client

    # Get factory manager
    try:
        factory_manager = (
            User.objects.filter(role=UserRole.FACTORY_MANAGER, email__isnull=False)
            .exclude(email="")
            .first()
        )

        if factory_manager:
            run_in_thread(
                _send_manufacturing_request_email_worker,
                factory_manager,
                note,
                contract,
                client,
            )
        else:
            logger.warning(
                "No factory manager found with email to send manufacturing request notification"
            )
    except Exception:
        logger.exception("Error while trying to send manufacturing request mail")


def _send_note_read_notification_worker(recipients, note, contract, client) -> None:
    """Actual mail sender for note read notification (runs inside a background thread)."""

    subject = f"تمت قراءة طلب التصنيع - عقد رقم {contract.contract_number}"

    # Load logo
    logo_path = settings.BASE_DIR / "static/images/logo.png"
    try:
        with open(logo_path, "rb") as logo_file:
            logo_data = base64.b64encode(logo_file.read()).decode("utf-8")
            logo_base64 = f"data:image/png;base64,{logo_data}"
    except FileNotFoundError:
        logo_base64 = ""

    # Send email to each recipient
    for recipient in recipients:
        context = {
            "recipient_name": recipient.full_name or recipient.email,
            "contract_number": contract.contract_number,
            "client_name": client.full_name_ar,
            "sales_rep_name": client.sales_rep.full_name
            if client.sales_rep
            else "غير محدد",
            "read_date": timezone.now().strftime("%Y-%m-%d %H:%M"),
            "current_year": timezone.now().year,
            "logo_base64": logo_base64,
        }

        # Render HTML template
        html_body = render_to_string(
            "contracts/email/manufacturing_note_read_notification.html", context
        )

        # Plain-text fallback
        text_body = (
            f"مرحباً {recipient.full_name or recipient.email},\n\n"
            f"تمت قراءة طلب التصنيع للعقد رقم {contract.contract_number}.\n"
            f"العميل: {client.full_name_ar}\n"
            f"المندوب: {client.sales_rep.full_name if client.sales_rep else 'غير محدد'}\n"
        )

        msg = EmailMultiAlternatives(
            subject=subject,
            body=text_body,
            from_email=settings.EMAIL_HOST_USER,
            to=[recipient.email],
        )
        msg.attach_alternative(html_body, "text/html")

        try:
            msg.send(fail_silently=False)
            logger.info(
                "Sent note read notification to %s for contract %s",
                recipient.email,
                contract.pk,
            )
        except Exception:
            logger.exception(
                "Failed to send note read notification to %s", recipient.email
            )


def send_note_read_notification(note) -> None:
    """
    Send email notification to sales rep and their team coordinator when a manufacturing request note is marked as read.
    Runs the email send inside a daemon thread.

    Args:
        note: ContractNote instance that was marked as read
    """
    # Get contract and client
    contract = note.contract
    client = contract.client

    # Get sales rep
    sales_rep = client.sales_rep
    if not sales_rep:
        logger.warning("No sales rep found for contract %s", contract.pk)
        return

    recipients = []

    # Add sales rep if they have an email
    if sales_rep.email:
        recipients.append(sales_rep)

    # Add team coordinator if the sales rep belongs to a team
    try:
        if hasattr(sales_rep, "team_member") and hasattr(sales_rep.team_member, "team"):
            team = sales_rep.team_member.team
            if team.coordinator and team.coordinator.email:
                recipients.append(team.coordinator)
    except Exception:
        logger.exception("Error while trying to get team coordinator")

    if recipients:
        run_in_thread(
            _send_note_read_notification_worker, recipients, note, contract, client
        )
    else:
        logger.warning(
            "No email recipients found for note read notification (contract %s)",
            contract.pk,
        )


def _send_pre_stage_two_request_notification_worker(recipients, contract) -> None:
    """إرسال إيميل لطلب ما قبل المرحلة الثانية (يعمل في thread منفصل)"""

    subject = f"طلب موافقة ما قبل المرحلة الثانية - عقد رقم {contract.contract_number}"

    # Load logo
    logo_path = settings.BASE_DIR / "static/images/logo.png"
    try:
        with open(logo_path, "rb") as logo_file:
            logo_data = base64.b64encode(logo_file.read()).decode("utf-8")
            logo_base64 = f"data:image/png;base64,{logo_data}"
    except FileNotFoundError:
        logo_base64 = ""

    client = contract.client
    sales_rep = client.sales_rep

    for recipient in recipients:
        context = {
            "recipient_name": recipient.full_name or recipient.email,
            "contract_number": contract.contract_number,
            "client_name": client.full_name_ar,
            "contract_value": contract.contract_value,
            "sales_rep_name": sales_rep.full_name if sales_rep else "غير محدد",
            "request_date": timezone.now().strftime("%Y-%m-%d %H:%M"),
            "current_year": timezone.now().year,
            "logo_base64": logo_base64,
            "stage_name": "ما قبل المرحلة الثانية",
        }

        html_body = render_to_string(
            "contracts/email/pre_stage_request_notification.html", context
        )

        text_body = (
            f"مرحباً {recipient.full_name or recipient.email},\n\n"
            f"تم طلب الانتقال إلى مرحلة ما قبل المرحلة الثانية للعقد رقم {contract.contract_number}.\n"
            f"العميل: {client.full_name_ar}\n"
            f"قيمة العقد: {contract.contract_value} ريال\n"
            f"المندوب: {sales_rep.full_name if sales_rep else 'غير محدد'}\n"
        )

        msg = EmailMultiAlternatives(
            subject=subject,
            body=text_body,
            from_email=settings.EMAIL_HOST_USER,
            to=[recipient.email],
        )
        msg.attach_alternative(html_body, "text/html")

        try:
            msg.send(fail_silently=False)
            logger.info(
                "Sent pre-stage-two request notification to %s for contract %s",
                recipient.email,
                contract.pk,
            )
        except Exception:
            logger.exception(
                "Failed to send pre-stage-two request notification to %s",
                recipient.email,
            )


def send_pre_stage_two_request_notification(contract) -> None:
    """
    إرسال إيميل إلى جميع المسؤولين والمحاسبين عند الانتقال إلى PRE_STAGE_TWO
    """
    from apps.authentication.models import User
    from apps.core.constants import UserRole

    recipients = User.objects.filter(
        role__in=[UserRole.ADMIN, UserRole.ACCOUNTANT],
        email__isnull=False,
        is_active=True,
    ).exclude(email="")

    if not recipients.exists():
        logger.warning(
            "No admins or accountants found for pre-stage-two notification (contract %s)",
            contract.pk,
        )
        return

    run_in_thread(
        _send_pre_stage_two_request_notification_worker,
        list(recipients),
        contract,
    )


def _send_pre_stage_three_request_notification_worker(recipients, contract) -> None:
    """إرسال إيميل لطلب ما قبل المرحلة الثالثة (يعمل في thread منفصل)"""

    subject = f"طلب موافقة ما قبل المرحلة الثالثة - عقد رقم {contract.contract_number}"

    # Load logo
    logo_path = settings.BASE_DIR / "static/images/logo.png"
    try:
        with open(logo_path, "rb") as logo_file:
            logo_data = base64.b64encode(logo_file.read()).decode("utf-8")
            logo_base64 = f"data:image/png;base64,{logo_data}"
    except FileNotFoundError:
        logo_base64 = ""

    client = contract.client
    sales_rep = client.sales_rep

    for recipient in recipients:
        context = {
            "recipient_name": recipient.full_name or recipient.email,
            "contract_number": contract.contract_number,
            "client_name": client.full_name_ar,
            "contract_value": contract.contract_value,
            "sales_rep_name": sales_rep.full_name if sales_rep else "غير محدد",
            "request_date": timezone.now().strftime("%Y-%m-%d %H:%M"),
            "current_year": timezone.now().year,
            "logo_base64": logo_base64,
            "stage_name": "ما قبل المرحلة الثالثة",
        }

        html_body = render_to_string(
            "contracts/email/pre_stage_request_notification.html", context
        )

        text_body = (
            f"مرحباً {recipient.full_name or recipient.email},\n\n"
            f"تم طلب الانتقال إلى مرحلة ما قبل المرحلة الثالثة للعقد رقم {contract.contract_number}.\n"
            f"العميل: {client.full_name_ar}\n"
            f"قيمة العقد: {contract.contract_value} ريال\n"
            f"المندوب: {sales_rep.full_name if sales_rep else 'غير محدد'}\n"
        )

        msg = EmailMultiAlternatives(
            subject=subject,
            body=text_body,
            from_email=settings.EMAIL_HOST_USER,
            to=[recipient.email],
        )
        msg.attach_alternative(html_body, "text/html")

        try:
            msg.send(fail_silently=False)
            logger.info(
                "Sent pre-stage-three request notification to %s for contract %s",
                recipient.email,
                contract.pk,
            )
        except Exception:
            logger.exception(
                "Failed to send pre-stage-three request notification to %s",
                recipient.email,
            )


def send_pre_stage_three_request_notification(contract) -> None:
    """
    إرسال إيميل إلى جميع المسؤولين والمحاسبين عند الانتقال إلى PRE_STAGE_THREE
    """
    from apps.authentication.models import User
    from apps.core.constants import UserRole

    recipients = User.objects.filter(
        role__in=[UserRole.ADMIN, UserRole.ACCOUNTANT],
        email__isnull=False,
        is_active=True,
    ).exclude(email="")

    if not recipients.exists():
        logger.warning(
            "No admins or accountants found for pre-stage-three notification (contract %s)",
            contract.pk,
        )
        return

    run_in_thread(
        _send_pre_stage_three_request_notification_worker,
        list(recipients),
        contract,
    )


def _send_note_approval_notification_worker(
    recipients, note, contract, client, is_approved
) -> None:
    """Send approval/rejection notification email (runs in background thread)."""

    status_text = "تمت الموافقة على" if is_approved else "تم رفض"
    subject = f"{status_text} طلب التصنيع - عقد رقم {contract.contract_number}"

    # Load logo
    logo_path = settings.BASE_DIR / "static/images/logo.png"
    try:
        with open(logo_path, "rb") as logo_file:
            logo_data = base64.b64encode(logo_file.read()).decode("utf-8")
            logo_base64 = f"data:image/png;base64,{logo_data}"
    except FileNotFoundError:
        logo_base64 = ""

    for recipient in recipients:
        context = {
            "recipient_name": recipient.full_name or recipient.email,
            "contract_number": contract.contract_number,
            "client_name": client.full_name_ar,
            "sales_rep_name": client.sales_rep.full_name
            if client.sales_rep
            else "غير محدد",
            "note_action": note.action,
            "note_description": note.description,
            "is_approved": is_approved,
            "rejection_reason": note.approval_rejection_reason
            if not is_approved
            else None,
            "decision_date": timezone.now().strftime("%Y-%m-%d %H:%M"),
            "current_year": timezone.now().year,
            "logo_base64": logo_base64,
        }

        html_body = render_to_string(
            "contracts/email/note_approval_notification.html", context
        )

        text_body = (
            f"مرحباً {recipient.full_name or recipient.email},\n\n"
            f"{status_text} طلب التصنيع للعقد رقم {contract.contract_number}.\n"
            f"العميل: {client.full_name_ar}\n"
            f"الإجراء: {note.action}\n"
        )

        msg = EmailMultiAlternatives(
            subject=subject,
            body=text_body,
            from_email=settings.EMAIL_HOST_USER,
            to=[recipient.email],
        )
        msg.attach_alternative(html_body, "text/html")

        try:
            msg.send(fail_silently=False)
            logger.info(
                "Sent approval notification to %s for contract %s (approved=%s)",
                recipient.email,
                contract.pk,
                is_approved,
            )
        except Exception:
            logger.exception(
                "Failed to send approval notification to %s", recipient.email
            )


def send_note_approval_notification(note) -> None:
    """Send email when note is approved."""
    _send_note_decision_notification(note, is_approved=True)


def send_note_rejection_notification(note) -> None:
    """Send email when note is rejected."""
    _send_note_decision_notification(note, is_approved=False)


def _send_note_decision_notification(note, is_approved: bool) -> None:
    """
    Send email notification to:
    1. Sales rep
    2. Team coordinator
    3. All admins
    """
    from apps.authentication.models import Admin

    contract = note.contract
    client = contract.client
    sales_rep = client.sales_rep

    recipients = []

    # 1. Add sales rep
    if sales_rep and sales_rep.email:
        recipients.append(sales_rep)

    # 2. Add team coordinator
    try:
        if sales_rep and hasattr(sales_rep, "team_member"):
            team = sales_rep.team_member.team
            if team.coordinator and team.coordinator.email:
                recipients.append(team.coordinator)
    except Exception:
        logger.exception("Error getting team coordinator")

    # 3. Add all admins with email
    admins = Admin.objects.filter(email__isnull=False, is_active=True).exclude(email="")
    recipients.extend(list(admins))

    if recipients:
        run_in_thread(
            _send_note_approval_notification_worker,
            recipients,
            note,
            contract,
            client,
            is_approved,
        )
    else:
        logger.warning(
            "No recipients found for note approval notification (contract %s)",
            contract.pk,
        )


def send_note_execution_notification(note) -> None:
    """Send email when note is executed."""
    from apps.authentication.models import Admin, Accountant

    contract = note.contract
    client = contract.client
    sales_rep = client.sales_rep

    recipients = []

    # 1. Add sales rep
    if sales_rep and sales_rep.email:
        recipients.append(sales_rep)

    # 2. Add team coordinator
    try:
        if sales_rep and hasattr(sales_rep, "team_member"):
            team = sales_rep.team_member.team
            if team.coordinator and team.coordinator.email:
                recipients.append(team.coordinator)
    except Exception:
        logger.exception("Error getting team coordinator")

    # 3. Add all admins with email
    admins = Admin.objects.filter(email__isnull=False, is_active=True).exclude(email="")
    recipients.extend(list(admins))

    # 4. Add all accountants with email
    accountants = Accountant.objects.filter(email__isnull=False, is_active=True).exclude(email="")
    recipients.extend(list(accountants))

    if recipients:
        run_in_thread(
            _send_note_execution_notification_worker,
            recipients,
            note,
            contract,
            client,
        )
    else:
        logger.warning(
            "No recipients found for note execution notification (contract %s)",
            contract.pk,
        )


def _send_note_execution_notification_worker(
    recipients, note, contract, client
) -> None:
    """Send execution notification email (runs in background thread)."""

    subject = f"تنفيذ ملاحظة عقد - عقد رقم {contract.contract_number}"

    # Load logo
    logo_path = settings.BASE_DIR / "static/images/logo.png"
    try:
        with open(logo_path, "rb") as logo_file:
            logo_data = base64.b64encode(logo_file.read()).decode("utf-8")
            logo_base64 = f"data:image/png;base64,{logo_data}"
    except FileNotFoundError:
        logo_base64 = ""

    for recipient in recipients:
        context = {
            "recipient_name": recipient.full_name or recipient.email,
            "contract_number": contract.contract_number,
            "client_name": client.full_name_ar,
            "sales_rep_name": client.sales_rep.full_name
            if client.sales_rep
            else "غير محدد",
            "note_action": note.action,
            "note_description": note.description,
            "execution_date": timezone.now().strftime("%Y-%m-%d %H:%M"),
            "current_year": timezone.now().year,
            "logo_base64": logo_base64,
        }

        html_body = render_to_string(
            "contracts/email/note_execution_notification.html", context
        )

        text_body = (
            f"مرحباً {recipient.full_name or recipient.email},\n\n"
            f"تم تنفيذ ملاحظة العقد رقم {contract.contract_number}.\n"
            f"العميل: {client.full_name_ar}\n"
            f"الإجراء: {note.action}\n"
        )

        msg = EmailMultiAlternatives(
            subject=subject,
            body=text_body,
            from_email=settings.EMAIL_HOST_USER,
            to=[recipient.email],
        )
        msg.attach_alternative(html_body, "text/html")

        try:
            msg.send(fail_silently=False)
            logger.info(
                "Sent execution notification to %s for contract %s",
                recipient.email,
                contract.pk,
            )
        except Exception:
            logger.exception(
                "Error sending execution notification to %s", recipient.email
            )


# ==================== Stage Transition Request Notifications ====================


def _send_stage_transition_request_worker(recipients, str_request) -> None:
    """Actual mail sender for stage transition request (runs in background thread)."""
    from apps.contracts.models import TransitionType

    contract = str_request.contract
    client = contract.client
    sales_rep = client.sales_rep

    transition_display = str_request.get_transition_type_display()
    subject = f"طلب نقل مرحلي جديد - عقد رقم {contract.contract_number}"

    # Load logo
    logo_path = settings.BASE_DIR / "static/images/logo.png"
    try:
        with open(logo_path, "rb") as logo_file:
            logo_data = base64.b64encode(logo_file.read()).decode("utf-8")
            logo_base64 = f"data:image/png;base64,{logo_data}"
    except FileNotFoundError:
        logo_base64 = ""

    for recipient in recipients:
        context = {
            "recipient_name": recipient.full_name or recipient.email,
            "contract_number": contract.contract_number,
            "client_name": client.full_name_ar,
            "contract_value": contract.contract_value,
            "sales_rep_name": sales_rep.full_name if sales_rep else "غير محدد",
            "transition_type": transition_display,
            "action": str_request.action,
            "description": str_request.description,
            "request_date": str_request.created_at.strftime("%Y-%m-%d %H:%M"),
            "current_year": timezone.now().year,
            "logo_base64": logo_base64,
        }

        html_body = render_to_string(
            "contracts/email/stage_transition_request.html", context
        )

        text_body = (
            f"مرحباً {recipient.full_name or recipient.email},\n\n"
            f"تم إنشاء طلب نقل مرحلي جديد للعقد رقم {contract.contract_number}.\n"
            f"نوع الانتقال: {transition_display}\n"
            f"العميل: {client.full_name_ar}\n"
            f"المندوب: {sales_rep.full_name if sales_rep else 'غير محدد'}\n"
        )

        msg = EmailMultiAlternatives(
            subject=subject,
            body=text_body,
            from_email=settings.EMAIL_HOST_USER,
            to=[recipient.email],
        )
        msg.attach_alternative(html_body, "text/html")

        try:
            msg.send(fail_silently=False)
            logger.info(
                "Sent stage transition request notification to %s for contract %s",
                recipient.email,
                contract.pk,
            )
        except Exception:
            logger.exception(
                "Failed to send stage transition request notification to %s",
                recipient.email,
            )


def send_stage_transition_request_notification(str_request) -> None:
    """
    Send email to accountants when a stage transition request is created.
    Only for Stage Two/Three transitions (Stage One auto-approves).
    """
    from apps.authentication.models import User
    from apps.contracts.models import TransitionType
    from apps.core.constants import UserRole

    # Stage One is auto-approved, no notification needed
    if str_request.transition_type == TransitionType.STAGE_ONE:
        return

    recipients = User.objects.filter(
        role__in=[UserRole.ADMIN, UserRole.ACCOUNTANT],
        email__isnull=False,
        is_active=True,
    ).exclude(email="")

    if not recipients.exists():
        logger.warning("No accountants found for stage transition notification")
        return

    run_in_thread(
        _send_stage_transition_request_worker,
        list(recipients),
        str_request,
    )


def _send_stage_transition_approval_worker(recipients, str_request) -> None:
    """Actual mail sender for stage transition approval (runs in background thread)."""
    contract = str_request.contract
    client = contract.client
    sales_rep = client.sales_rep

    transition_display = str_request.get_transition_type_display()
    subject = f"تمت الموافقة على طلب النقل المرحلي - عقد رقم {contract.contract_number}"

    # Load logo
    logo_path = settings.BASE_DIR / "static/images/logo.png"
    try:
        with open(logo_path, "rb") as logo_file:
            logo_data = base64.b64encode(logo_file.read()).decode("utf-8")
            logo_base64 = f"data:image/png;base64,{logo_data}"
    except FileNotFoundError:
        logo_base64 = ""

    for recipient in recipients:
        context = {
            "recipient_name": recipient.full_name or recipient.email,
            "contract_number": contract.contract_number,
            "client_name": client.full_name_ar,
            "contract_value": contract.contract_value,
            "sales_rep_name": sales_rep.full_name if sales_rep else "غير محدد",
            "transition_type": transition_display,
            "action": str_request.action,
            "responsed_by": str_request.responsed_by.full_name if str_request.responsed_by else "غير محدد",
            "approval_date": str_request.responsed_at.strftime("%Y-%m-%d %H:%M") if str_request.responsed_at else "",
            "current_year": timezone.now().year,
            "logo_base64": logo_base64,
        }

        html_body = render_to_string(
            "contracts/email/stage_transition_approved.html", context
        )

        text_body = (
            f"مرحباً {recipient.full_name or recipient.email},\n\n"
            f"تمت الموافقة على طلب النقل المرحلي للعقد رقم {contract.contract_number}.\n"
            f"نوع الانتقال: {transition_display}\n"
            f"العميل: {client.full_name_ar}\n"
        )

        msg = EmailMultiAlternatives(
            subject=subject,
            body=text_body,
            from_email=settings.EMAIL_HOST_USER,
            to=[recipient.email],
        )
        msg.attach_alternative(html_body, "text/html")

        try:
            msg.send(fail_silently=False)
            logger.info(
                "Sent stage transition approval notification to %s for contract %s",
                recipient.email,
                contract.pk,
            )
        except Exception:
            logger.exception(
                "Failed to send stage transition approval notification to %s",
                recipient.email,
            )


def send_stage_transition_approval_notification(str_request) -> None:
    """
    Send email when stage transition request is approved.
    Notify: sales rep, coordinator, admins
    """
    from apps.authentication.models import User
    from apps.core.constants import UserRole

    contract = str_request.contract
    client = contract.client
    sales_rep = client.sales_rep

    recipients = []

    # 1. Add sales rep
    if sales_rep and sales_rep.email:
        recipients.append(sales_rep)

    # 2. Add team coordinator
    try:
        if sales_rep and hasattr(sales_rep, "team_member"):
            team = sales_rep.team_member.team
            if team.coordinator and team.coordinator.email:
                recipients.append(team.coordinator)
    except Exception:
        logger.exception("Error getting team coordinator")

    # 3. Add admins
    admins = User.objects.filter(
        role=UserRole.ADMIN,
        email__isnull=False,
        is_active=True,
    ).exclude(email="")
    recipients.extend(list(admins))

    if recipients:
        run_in_thread(
            _send_stage_transition_approval_worker,
            recipients,
            str_request,
        )
    else:
        logger.warning(
            "No recipients found for stage transition approval notification (contract %s)",
            contract.pk,
        )


def _send_stage_transition_rejection_worker(recipients, str_request) -> None:
    """Actual mail sender for stage transition rejection (runs in background thread)."""
    contract = str_request.contract
    client = contract.client
    sales_rep = client.sales_rep

    transition_display = str_request.get_transition_type_display()
    subject = f"تم رفض طلب النقل المرحلي - عقد رقم {contract.contract_number}"

    # Load logo
    logo_path = settings.BASE_DIR / "static/images/logo.png"
    try:
        with open(logo_path, "rb") as logo_file:
            logo_data = base64.b64encode(logo_file.read()).decode("utf-8")
            logo_base64 = f"data:image/png;base64,{logo_data}"
    except FileNotFoundError:
        logo_base64 = ""

    for recipient in recipients:
        context = {
            "recipient_name": recipient.full_name or recipient.email,
            "contract_number": contract.contract_number,
            "client_name": client.full_name_ar,
            "contract_value": contract.contract_value,
            "sales_rep_name": sales_rep.full_name if sales_rep else "غير محدد",
            "transition_type": transition_display,
            "action": str_request.action,
            "rejection_reason": str_request.rejection_reason,
            "responsed_by": str_request.responsed_by.full_name if str_request.responsed_by else "غير محدد",
            "rejection_date": str_request.responsed_at.strftime("%Y-%m-%d %H:%M") if str_request.responsed_at else "",
            "current_year": timezone.now().year,
            "logo_base64": logo_base64,
        }

        html_body = render_to_string(
            "contracts/email/stage_transition_rejected.html", context
        )

        text_body = (
            f"مرحباً {recipient.full_name or recipient.email},\n\n"
            f"تم رفض طلب النقل المرحلي للعقد رقم {contract.contract_number}.\n"
            f"نوع الانتقال: {transition_display}\n"
            f"السبب: {str_request.rejection_reason}\n"
            f"العميل: {client.full_name_ar}\n"
        )

        msg = EmailMultiAlternatives(
            subject=subject,
            body=text_body,
            from_email=settings.EMAIL_HOST_USER,
            to=[recipient.email],
        )
        msg.attach_alternative(html_body, "text/html")

        try:
            msg.send(fail_silently=False)
            logger.info(
                "Sent stage transition rejection notification to %s for contract %s",
                recipient.email,
                contract.pk,
            )
        except Exception:
            logger.exception(
                "Failed to send stage transition rejection notification to %s",
                recipient.email,
            )


def send_stage_transition_rejection_notification(str_request) -> None:
    """
    Send email when stage transition request is rejected.
    Notify: sales rep, coordinator, admins
    """
    from apps.authentication.models import User
    from apps.core.constants import UserRole

    contract = str_request.contract
    client = contract.client
    sales_rep = client.sales_rep

    recipients = []

    # 1. Add sales rep
    if sales_rep and sales_rep.email:
        recipients.append(sales_rep)

    # 2. Add team coordinator
    try:
        if sales_rep and hasattr(sales_rep, "team_member"):
            team = sales_rep.team_member.team
            if team.coordinator and team.coordinator.email:
                recipients.append(team.coordinator)
    except Exception:
        logger.exception("Error getting team coordinator")

    # 3. Add admins
    admins = User.objects.filter(
        role=UserRole.ADMIN,
        email__isnull=False,
        is_active=True,
    ).exclude(email="")
    recipients.extend(list(admins))

    if recipients:
        run_in_thread(
            _send_stage_transition_rejection_worker,
            recipients,
            str_request,
        )
    else:
        logger.warning(
            "No recipients found for stage transition rejection notification (contract %s)",
            contract.pk,
        )


# ==================== Manufacturing Request Notifications ====================


def _send_manufacturing_request_notification_worker(recipients, mfg_request) -> None:
    """Actual mail sender for manufacturing request (runs in background thread)."""
    contract = mfg_request.contract
    client = contract.client
    sales_rep = client.sales_rep

    transition_display = mfg_request.stage_transition_request.get_transition_type_display()
    subject = f"طلب تصنيع جديد - عقد رقم {contract.contract_number}"

    # Load logo
    logo_path = settings.BASE_DIR / "static/images/logo.png"
    try:
        with open(logo_path, "rb") as logo_file:
            logo_data = base64.b64encode(logo_file.read()).decode("utf-8")
            logo_base64 = f"data:image/png;base64,{logo_data}"
    except FileNotFoundError:
        logo_base64 = ""

    for recipient in recipients:
        context = {
            "recipient_name": recipient.full_name or recipient.email,
            "contract_number": contract.contract_number,
            "client_name": client.full_name_ar,
            "client_phone": client.phone_number,
            "client_city": client.city,
            "sales_rep_name": sales_rep.full_name if sales_rep else "غير محدد",
            "transition_type": transition_display,
            "action": mfg_request.action,
            "description": mfg_request.description,
            "created_at": mfg_request.created_at.strftime("%Y-%m-%d %H:%M"),
            "current_year": timezone.now().year,
            "logo_base64": logo_base64,
        }

        html_body = render_to_string(
            "contracts/email/manufacturing_request_created.html", context
        )

        text_body = (
            f"مرحباً {recipient.full_name or recipient.email},\n\n"
            f"تم إنشاء طلب تصنيع جديد للعقد رقم {contract.contract_number}.\n"
            f"العميل: {client.full_name_ar}\n"
            f"الإجراء: {mfg_request.action}\n"
        )

        msg = EmailMultiAlternatives(
            subject=subject,
            body=text_body,
            from_email=settings.EMAIL_HOST_USER,
            to=[recipient.email],
        )
        msg.attach_alternative(html_body, "text/html")

        try:
            msg.send(fail_silently=False)
            logger.info(
                "Sent manufacturing request notification to %s for contract %s",
                recipient.email,
                contract.pk,
            )
        except Exception:
            logger.exception(
                "Failed to send manufacturing request notification to %s",
                recipient.email,
            )


def send_manufacturing_request_notification(mfg_request) -> None:
    """
    Send email to factory manager when a manufacturing request is created.
    """
    from apps.authentication.models import User
    from apps.core.constants import UserRole

    recipients = User.objects.filter(
        role__in=[UserRole.ADMIN, UserRole.FACTORY_MANAGER],
        email__isnull=False,
        is_active=True,
    ).exclude(email="")

    if not recipients.exists():
        logger.warning("No factory managers found for manufacturing request notification")
        return

    run_in_thread(
        _send_manufacturing_request_notification_worker,
        list(recipients),
        mfg_request,
    )


def _send_manufacturing_approval_worker(recipients, mfg_request) -> None:
    """Actual mail sender for manufacturing approval (runs in background thread)."""
    contract = mfg_request.contract
    client = contract.client
    sales_rep = client.sales_rep

    transition_display = mfg_request.stage_transition_request.get_transition_type_display()
    subject = f"تم قبول طلب التصنيع - عقد رقم {contract.contract_number}"

    # Load logo
    logo_path = settings.BASE_DIR / "static/images/logo.png"
    try:
        with open(logo_path, "rb") as logo_file:
            logo_data = base64.b64encode(logo_file.read()).decode("utf-8")
            logo_base64 = f"data:image/png;base64,{logo_data}"
    except FileNotFoundError:
        logo_base64 = ""

    for recipient in recipients:
        context = {
            "recipient_name": recipient.full_name or recipient.email,
            "contract_number": contract.contract_number,
            "client_name": client.full_name_ar,
            "sales_rep_name": sales_rep.full_name if sales_rep else "غير محدد",
            "transition_type": transition_display,
            "action": mfg_request.action,
            "description": mfg_request.description,
            "responsed_by": mfg_request.responsed_by.full_name if mfg_request.responsed_by else "غير محدد",
            "approval_date": mfg_request.responsed_at.strftime("%Y-%m-%d %H:%M") if mfg_request.responsed_at else "",
            "current_year": timezone.now().year,
            "logo_base64": logo_base64,
        }

        html_body = render_to_string(
            "contracts/email/manufacturing_approved.html", context
        )

        text_body = (
            f"مرحباً {recipient.full_name or recipient.email},\n\n"
            f"تم قبول طلب التصنيع للعقد رقم {contract.contract_number}.\n"
            f"العميل: {client.full_name_ar}\n"
            f"الإجراء: {mfg_request.action}\n"
            f"سيتم التنفيذ قريباً.\n"
        )

        msg = EmailMultiAlternatives(
            subject=subject,
            body=text_body,
            from_email=settings.EMAIL_HOST_USER,
            to=[recipient.email],
        )
        msg.attach_alternative(html_body, "text/html")

        try:
            msg.send(fail_silently=False)
            logger.info(
                "Sent manufacturing approval notification to %s for contract %s",
                recipient.email,
                contract.pk,
            )
        except Exception:
            logger.exception(
                "Failed to send manufacturing approval notification to %s",
                recipient.email,
            )


def send_manufacturing_approval_notification(mfg_request) -> None:
    """
    Send email when manufacturing request is approved.
    Notify: sales rep, coordinator, admins
    """
    from apps.authentication.models import User
    from apps.core.constants import UserRole

    contract = mfg_request.contract
    client = contract.client
    sales_rep = client.sales_rep

    recipients = []

    # 1. Add sales rep
    if sales_rep and sales_rep.email:
        recipients.append(sales_rep)

    # 2. Add team coordinator
    try:
        if sales_rep and hasattr(sales_rep, "team_member"):
            coordinator = sales_rep.team_member.team.coordinator
            if coordinator and coordinator.email:
                recipients.append(coordinator)
    except Exception:
        pass  # No team member or coordinator

    # 3. Add admins
    admins = User.objects.filter(
        role=UserRole.ADMIN, email__isnull=False, is_active=True
    ).exclude(email="")
    recipients.extend(admins)

    if recipients:
        run_in_thread(
            _send_manufacturing_approval_worker,
            recipients,
            mfg_request,
        )
    else:
        logger.warning(
            "No recipients found for manufacturing approval notification (contract %s)",
            contract.pk,
        )


def _send_manufacturing_execution_worker(recipients, mfg_request) -> None:
    """Actual mail sender for manufacturing execution (runs in background thread)."""
    contract = mfg_request.contract
    client = contract.client
    sales_rep = client.sales_rep

    transition_display = mfg_request.stage_transition_request.get_transition_type_display()
    subject = f"تم تنفيذ طلب التصنيع - عقد رقم {contract.contract_number}"

    # Load logo
    logo_path = settings.BASE_DIR / "static/images/logo.png"
    try:
        with open(logo_path, "rb") as logo_file:
            logo_data = base64.b64encode(logo_file.read()).decode("utf-8")
            logo_base64 = f"data:image/png;base64,{logo_data}"
    except FileNotFoundError:
        logo_base64 = ""

    for recipient in recipients:
        context = {
            "recipient_name": recipient.full_name or recipient.email,
            "contract_number": contract.contract_number,
            "client_name": client.full_name_ar,
            "sales_rep_name": sales_rep.full_name if sales_rep else "غير محدد",
            "transition_type": transition_display,
            "action": mfg_request.action,
            "description": mfg_request.description,
            "responsed_by": mfg_request.responsed_by.full_name if mfg_request.responsed_by else "غير محدد",
            "execution_date": mfg_request.responsed_at.strftime("%Y-%m-%d %H:%M") if mfg_request.responsed_at else "",
            "current_year": timezone.now().year,
            "logo_base64": logo_base64,
        }

        html_body = render_to_string(
            "contracts/email/manufacturing_executed.html", context
        )

        text_body = (
            f"مرحباً {recipient.full_name or recipient.email},\n\n"
            f"تم تنفيذ طلب التصنيع للعقد رقم {contract.contract_number}.\n"
            f"العميل: {client.full_name_ar}\n"
            f"الإجراء: {mfg_request.action}\n"
        )

        msg = EmailMultiAlternatives(
            subject=subject,
            body=text_body,
            from_email=settings.EMAIL_HOST_USER,
            to=[recipient.email],
        )
        msg.attach_alternative(html_body, "text/html")

        try:
            msg.send(fail_silently=False)
            logger.info(
                "Sent manufacturing execution notification to %s for contract %s",
                recipient.email,
                contract.pk,
            )
        except Exception:
            logger.exception(
                "Failed to send manufacturing execution notification to %s",
                recipient.email,
            )


def send_manufacturing_execution_notification(mfg_request) -> None:
    """
    Send email when manufacturing request is executed.
    Notify: sales rep, coordinator, admins, accountants
    """
    from apps.authentication.models import User
    from apps.core.constants import UserRole

    contract = mfg_request.contract
    client = contract.client
    sales_rep = client.sales_rep

    recipients = []

    # 1. Add sales rep
    if sales_rep and sales_rep.email:
        recipients.append(sales_rep)

    # 2. Add team coordinator
    try:
        if sales_rep and hasattr(sales_rep, "team_member"):
            team = sales_rep.team_member.team
            if team.coordinator and team.coordinator.email:
                recipients.append(team.coordinator)
    except Exception:
        logger.exception("Error getting team coordinator")

    # 3. Add admins and accountants
    staff = User.objects.filter(
        role__in=[UserRole.ADMIN, UserRole.ACCOUNTANT],
        email__isnull=False,
        is_active=True,
    ).exclude(email="")
    recipients.extend(list(staff))

    if recipients:
        run_in_thread(
            _send_manufacturing_execution_worker,
            recipients,
            mfg_request,
        )
    else:
        logger.warning(
            "No recipients found for manufacturing execution notification (contract %s)",
            contract.pk,
        )


def _send_manufacturing_rejection_worker(recipients, mfg_request) -> None:
    """Actual mail sender for manufacturing rejection (runs in background thread)."""
    contract = mfg_request.contract
    client = contract.client
    sales_rep = client.sales_rep

    transition_display = mfg_request.stage_transition_request.get_transition_type_display()
    subject = f"تم رفض طلب التصنيع - عقد رقم {contract.contract_number}"

    # Load logo
    logo_path = settings.BASE_DIR / "static/images/logo.png"
    try:
        with open(logo_path, "rb") as logo_file:
            logo_data = base64.b64encode(logo_file.read()).decode("utf-8")
            logo_base64 = f"data:image/png;base64,{logo_data}"
    except FileNotFoundError:
        logo_base64 = ""

    for recipient in recipients:
        context = {
            "recipient_name": recipient.full_name or recipient.email,
            "contract_number": contract.contract_number,
            "client_name": client.full_name_ar,
            "sales_rep_name": sales_rep.full_name if sales_rep else "غير محدد",
            "transition_type": transition_display,
            "action": mfg_request.action,
            "rejection_reason": mfg_request.rejection_reason,
            "responsed_by": mfg_request.responsed_by.full_name if mfg_request.responsed_by else "غير محدد",
            "rejection_date": mfg_request.responsed_at.strftime("%Y-%m-%d %H:%M") if mfg_request.responsed_at else "",
            "current_year": timezone.now().year,
            "logo_base64": logo_base64,
        }

        html_body = render_to_string(
            "contracts/email/manufacturing_rejected.html", context
        )

        text_body = (
            f"مرحباً {recipient.full_name or recipient.email},\n\n"
            f"تم رفض طلب التصنيع للعقد رقم {contract.contract_number}.\n"
            f"السبب: {mfg_request.rejection_reason}\n"
            f"العميل: {client.full_name_ar}\n"
        )

        msg = EmailMultiAlternatives(
            subject=subject,
            body=text_body,
            from_email=settings.EMAIL_HOST_USER,
            to=[recipient.email],
        )
        msg.attach_alternative(html_body, "text/html")

        try:
            msg.send(fail_silently=False)
            logger.info(
                "Sent manufacturing rejection notification to %s for contract %s",
                recipient.email,
                contract.pk,
            )
        except Exception:
            logger.exception(
                "Failed to send manufacturing rejection notification to %s",
                recipient.email,
            )


def send_manufacturing_rejection_notification(mfg_request) -> None:
    """
    Send email when manufacturing request is rejected.
    Notify: sales rep, coordinator, admins
    """
    from apps.authentication.models import User
    from apps.core.constants import UserRole

    contract = mfg_request.contract
    client = contract.client
    sales_rep = client.sales_rep

    recipients = []

    # 1. Add sales rep
    if sales_rep and sales_rep.email:
        recipients.append(sales_rep)

    # 2. Add team coordinator
    try:
        if sales_rep and hasattr(sales_rep, "team_member"):
            team = sales_rep.team_member.team
            if team.coordinator and team.coordinator.email:
                recipients.append(team.coordinator)
    except Exception:
        logger.exception("Error getting team coordinator")

    # 3. Add admins
    admins = User.objects.filter(
        role=UserRole.ADMIN,
        email__isnull=False,
        is_active=True,
    ).exclude(email="")
    recipients.extend(list(admins))

    if recipients:
        run_in_thread(
            _send_manufacturing_rejection_worker,
            recipients,
            mfg_request,
        )
    else:
        logger.warning(
            "No recipients found for manufacturing rejection notification (contract %s)",
            contract.pk,
        )
