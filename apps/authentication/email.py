import base64

from django.conf import settings
from django.core.mail import EmailMultiAlternatives
from django.template.loader import render_to_string
from django.utils import timezone


def send_reset_code_email(user, code):
    subject = "Your Password Reset Code"

    logo_path = settings.BASE_DIR / "static/images/logo.png"
    try:
        with open(logo_path, "rb") as logo_file:
            logo_data = base64.b64encode(logo_file.read()).decode("utf-8")
            logo_base64 = f"data:image/png;base64,{logo_data}"
    except FileNotFoundError:
        logo_base64 = ""
        print(f"Warning: Logo file not found at {logo_path}")

    html_message = render_to_string(
        "authentication/email/password_reset_email.html",
        {
            "user": user,
            "code": code,
            "current_year": timezone.now().year,
            "logo_base64": logo_base64,
        },
    )

    email = EmailMultiAlternatives(
        subject=subject,
        from_email=settings.EMAIL_HOST_USER,
        to=[user.email],
    )

    email.attach_alternative(html_message, "text/html")

    email.send()
