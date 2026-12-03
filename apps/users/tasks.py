from datetime import timedelta
from typing import Optional

from celery import shared_task
from django.conf import settings
from django.core.mail import send_mail
from django.utils import timezone, translation
from django.utils.translation import gettext

from apps.users.caches import OneTimePasswordCacheAccessor
from apps.users.models import Friendship, User

STALE_FRIEND_REQUEST_DAYS = 30


@shared_task
def send_verification_email(user_id: int) -> None:
    """Send the one time password to the user in the user's language."""
    user: Optional[User] = User.objects.filter(id=user_id).first()
    code: Optional[str] = OneTimePasswordCacheAccessor.get(user_id)
    if user is None or code is None:
        return

    with translation.override(user.preferred_language):
        subject: str = gettext("Your Movie Night verification code")
        message: str = gettext("Your code: %(code)s. It is valid for 5 minutes.") % {
            "code": code
        }
    send_mail(subject, message, settings.DEFAULT_FROM_EMAIL, [user.email])


@shared_task
def send_friend_request_email(friendship_id: int) -> None:
    """Tell the receiver about a new friend request in the receiver's language."""
    friendship: Optional[Friendship] = (
        Friendship.objects.select_related("from_user", "to_user")
        .filter(id=friendship_id)
        .first()
    )
    if friendship is None:
        return

    receiver: User = friendship.to_user
    with translation.override(receiver.preferred_language):
        subject: str = gettext("New friend request")
        message: str = gettext("%(name)s wants to be your friend on Movie Night.") % {
            "name": friendship.from_user.username
        }
    send_mail(subject, message, settings.DEFAULT_FROM_EMAIL, [receiver.email])


@shared_task
def delete_stale_friend_requests() -> int:
    """Periodic: delete friend requests that nobody answered for 30 days."""
    border = timezone.now() - timedelta(days=STALE_FRIEND_REQUEST_DAYS)
    deleted_count, _ = Friendship.objects.filter(
        status=Friendship.STATUS_PENDING,
        created_at__lt=border,
    ).delete()
    return deleted_count
