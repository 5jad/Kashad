"""Account emails: verify address, reset password. Tokens are signed, never stored."""

from celery import shared_task
from django.conf import settings
from django.contrib.auth.tokens import default_token_generator
from django.core import signing
from django.utils.encoding import force_bytes
from django.utils.http import urlsafe_base64_encode

from apps.core.email import frontend_url, send

from .models import User

VERIFY_SALT = "kashad.verify-email"


def make_verify_token(user: User) -> str:
    return signing.dumps({"u": str(user.pk), "e": user.email}, salt=VERIFY_SALT)


def read_verify_token(token: str) -> User | None:
    try:
        data = signing.loads(token, salt=VERIFY_SALT, max_age=settings.EMAIL_VERIFY_MAX_AGE)
    except signing.BadSignature:  # includes SignatureExpired
        return None
    # The token is bound to the address: changing the email invalidates older links.
    return User.objects.filter(pk=data.get("u"), email=data.get("e"), is_active=True).first()


@shared_task
def send_verification(user_id: str) -> None:
    user = User.objects.filter(pk=user_id, email_verified_at__isnull=True).first()
    if user is None:
        return
    link = frontend_url(f"/verify-email?token={make_verify_token(user)}")
    send(
        user.email,
        "أكّد إيميلك بكاشاد",
        [f"هلا {user.full_name}،", "اضغط الزر حتى تأكد إن هذا الإيميل إلك. الرابط يشتغل 48 ساعة."],
        ("تأكيد الإيميل", link),
    )


@shared_task
def send_password_reset(user_id: str) -> None:
    user = User.objects.filter(pk=user_id, is_active=True).first()
    if user is None:
        return
    uid = urlsafe_base64_encode(force_bytes(user.pk))
    token = default_token_generator.make_token(user)
    send(
        user.email,
        "استعادة كلمة المرور بكاشاد",
        [
            f"هلا {user.full_name}،",
            "طلبت تغيير كلمة المرور. الرابط يشتغل ساعتين ولمرة وحدة.",
            "إذا ما طلبت هذا، تجاهل الإيميل وحسابك يبقى مثل ما هو.",
        ],
        ("تعيين كلمة مرور جديدة", frontend_url(f"/reset-password?uid={uid}&token={token}")),
    )
