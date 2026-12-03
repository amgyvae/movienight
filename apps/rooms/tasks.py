from datetime import timedelta
from typing import Optional

from celery import shared_task
from django.conf import settings
from django.core.mail import send_mail
from django.utils import timezone, translation
from django.utils.translation import gettext

from apps.rooms.caches import RoomCardCacheAccessor
from apps.rooms.models import Room, RoomMember
from apps.users.models import User

STALE_OPEN_HOURS = 24
STALE_VOTING_HOURS = 48


@shared_task
def send_room_invites(room_id: int, user_ids: list[int]) -> int:
    """On demand: send the room code to every friend in the friend's language."""
    room: Optional[Room] = (
        Room.objects.select_related("owner").filter(id=room_id).first()
    )
    if room is None or room.status != Room.STATUS_OPEN:
        return 0
    sent_count = 0
    for user in User.objects.filter(id__in=user_ids):
        with translation.override(user.preferred_language):
            subject: str = gettext('Invitation to the room "%(name)s"') % {
                "name": room.name
            }
            message: str = gettext(
                "%(owner)s invites you to watch a movie together. Room code: %(code)s"
            ) % {"owner": room.owner.username, "code": room.code}
        send_mail(subject, message, settings.DEFAULT_FROM_EMAIL, [user.email])
        sent_count += 1
    return sent_count


@shared_task
def notify_voting_started(room_id: int) -> int:
    """On demand: tell every member in the member's language that voting started."""
    room: Optional[Room] = Room.objects.filter(id=room_id).first()
    if room is None:
        return 0
    sent_count = 0
    members = RoomMember.objects.filter(room=room).select_related("user")
    for member in members:
        with translation.override(member.user.preferred_language):
            subject: str = gettext("Voting has started")
            message: str = gettext(
                'Voting in the room "%(name)s" has started. Open the app and vote!'
            ) % {"name": room.name}
        send_mail(subject, message, settings.DEFAULT_FROM_EMAIL, [member.user.email])
        sent_count += 1
    return sent_count


@shared_task
def close_stale_rooms() -> int:
    """Periodic: close rooms that were forgotten (open for 24 h or voting for 48 h)."""
    now = timezone.now()
    stale_rooms = Room.objects.filter(
        status=Room.STATUS_OPEN,
        created_at__lt=now - timedelta(hours=STALE_OPEN_HOURS),
    ) | Room.objects.filter(
        status=Room.STATUS_VOTING,
        updated_at__lt=now - timedelta(hours=STALE_VOTING_HOURS),
    )
    room_ids: list[int] = list(stale_rooms.values_list("id", flat=True))
    Room.objects.filter(id__in=room_ids).update(status=Room.STATUS_FINISHED)
    for room_id in room_ids:
        RoomCardCacheAccessor.delete(room_id)
    return len(room_ids)
