import logging

from django.conf import settings
from django.core.mail import EmailMultiAlternatives
from django.template.loader import render_to_string
from django.utils import timezone

from apps.core.utils import run_in_thread


logger = logging.getLogger(__name__)


def _send_client_viewed_mail(viewer, client) -> None:
    """Actual mail sender (runs inside a background thread)."""

    subject = f"تم عرض بيانات العميل: {client.full_name_ar}"

    context = {
        "client_owner": client.sales_rep,
        "viewer": viewer,
        "client_name": client.full_name_ar,
        "client_phone": client.phone_number,
        "viewed_at": timezone.now(),
    }

    # Render HTML template
    html_body = render_to_string(
        "clients/email/client_viewed_notification.html", context
    )

    # Plain-text fallback
    text_body = (
        f"مرحباً {client.sales_rep.full_name or client.sales_rep.email},\n\n"
        f"قام {viewer.full_name or viewer.email} بعرض بيانات العميل {client.full_name_ar}.\n"
    )

    msg = EmailMultiAlternatives(
        subject=subject,
        body=text_body,
        from_email=settings.EMAIL_HOST_USER,
        to=[client.sales_rep.email],
    )
    msg.attach_alternative(html_body, "text/html")

    try:
        msg.send(fail_silently=False)
        logger.info(
            "Sent client-viewed mail to %s for client %s",
            client.sales_rep.email,
            client.pk,
        )
    except Exception:
        logger.exception("Failed to send client-viewed mail")


def send_client_viewed_mail(viewer, client) -> None:
    """
    Public API: call this from your views.
    Runs the email send inside a daemon thread.
    """
    run_in_thread(_send_client_viewed_mail, viewer, client)


def _send_manufacturing_request_mail(factory_manager, activity, client) -> None:
    """Actual mail sender for manufacturing request (runs inside a background thread)."""

    subject = f"طلب تصنيع جديد - {client.full_name_ar}"

    context = {
        "factory_manager": factory_manager,
        "client_name": client.full_name_ar,
        "client_phone": client.phone_number,
        "client_city": client.city,
        "created_at": activity.created_at,
        "sales_rep_name": client.sales_rep.full_name
        if client.sales_rep
        else "غير محدد",
        "activity_description": activity.description,
    }

    # Render HTML template
    html_body = render_to_string(
        "clients/email/manufacturing_request_notification.html", context
    )

    # Plain-text fallback
    text_body = (
        f"مرحباً {factory_manager.full_name or factory_manager.email},\n\n"
        f"تم إنشاء طلب تصنيع جديد للعميل {client.full_name_ar}.\n"
        f"التفاصيل: {activity.description}\n"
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
            "Sent manufacturing request mail to %s for client %s",
            factory_manager.email,
            client.pk,
        )
    except Exception:
        logger.exception("Failed to send manufacturing request mail")


def send_manufacturing_request_mail(activity, client) -> None:
    """
    Public API: Send email to factory manager when a manufacturing request is created.
    Runs the email send inside a daemon thread.
    """
    from apps.authentication.models import User
    from apps.core.constants import UserRole

    # Get factory manager
    try:
        factory_manager = (
            User.objects.filter(role=UserRole.FACTORY_MANAGER, email__isnull=False)
            .exclude(email="")
            .first()
        )

        if factory_manager:
            run_in_thread(
                _send_manufacturing_request_mail, factory_manager, activity, client
            )
        else:
            logger.warning(
                "No factory manager found with email to send manufacturing request notification"
            )
    except Exception:
        logger.exception("Error while trying to send manufacturing request mail")
