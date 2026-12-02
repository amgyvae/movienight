from datetime import timedelta

from celery import shared_task

from django.conf import settings
from django.core.mail import send_mail
from django.utils import timezone, translation
from django.utils.translation import gettext

from apps.core.constants import SECONDS_IN_MINUTE, TTL_OTP
from apps.users.constants import STALE_FRIEND_REQUEST_DAYS, UNVERIFIED_ACCOUNT_DAYS
from apps.users.models import Friendship, User
from apps.users.services.otp import read_otp


@shared_task(autoretry_for=(OSError,), retry_backoff=True, max_retries=3)
def send_otp_email(user_id: int, purpose: str) -> None:
    """Send the OTP in the user's language. The code is read from Redis, not from the arguments."""
    user = User.objects.filter(pk=user_id).first()
    code = read_otp(user_id, purpose)
    if user is None or code is None:
        return
    with translation.override(user.preferred_language):
        subject = gettext('Your Movie Night verification code')
        body = gettext('Your code: %(code)s. It expires in %(minutes)d minutes.') % {
            'code': code,
            'minutes': TTL_OTP // SECONDS_IN_MINUTE,
        }
    send_mail(subject, body, settings.DEFAULT_FROM_EMAIL, [user.email])


@shared_task(autoretry_for=(OSError,), retry_backoff=True, max_retries=3)
def notify_friend_request(friendship_id: int) -> None:
    """Email the receiver about a new friend request in their language."""
    friendship = (
        Friendship.objects.select_related('from_user', 'to_user').filter(pk=friendship_id).first()
    )
    if friendship is None:
        return
    receiver = friendship.to_user
    with translation.override(receiver.preferred_language):
        subject = gettext('New friend request')
        body = gettext('%(name)s wants to be your friend on Movie Night.') % {
            'name': friendship.from_user.username,
        }
    send_mail(subject, body, settings.DEFAULT_FROM_EMAIL, [receiver.email])


@shared_task
def delete_stale_friend_requests() -> int:
    """Periodic: remove pending requests older than STALE_FRIEND_REQUEST_DAYS."""
    cutoff = timezone.now() - timedelta(days=STALE_FRIEND_REQUEST_DAYS)
    deleted, _details = Friendship.objects.filter(
        status=Friendship.STATUS_PENDING, created_at__lt=cutoff
    ).delete()
    return deleted


@shared_task
def purge_unverified_accounts() -> int:
    """Periodic: delete accounts that never confirmed the email and never logged in."""
    cutoff = timezone.now() - timedelta(days=UNVERIFIED_ACCOUNT_DAYS)
    deleted, _details = User.objects.filter(
        is_email_verified=False,
        is_staff=False,
        is_superuser=False,
        last_login__isnull=True,
        created_at__lt=cutoff,
    ).delete()
    return deleted
