import secrets

from django.conf import settings
from django.db.models import (
    CASCADE,
    BooleanField,
    CharField,
    ForeignKey,
    Index,
    UniqueConstraint,
)
from django.utils.translation import gettext_lazy

from apps.core.models import AbstractBaseModel

CODE_LENGTH = 6
CODE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"  # without 0/O and 1/I


def generate_room_code() -> str:
    """Return a random code like 'K7MXQ2'. secrets, so it cannot be guessed."""
    return "".join(secrets.choice(CODE_ALPHABET) for _ in range(CODE_LENGTH))


class Room(AbstractBaseModel):
    """Room where friends choose a movie together."""

    NAME_MAX_LEN = 150
    STATUS_MAX_LEN = 20
    STATUS_OPEN = "open"
    STATUS_VOTING = "voting"
    STATUS_FINISHED = "finished"
    STATUS_CHOICES = (
        (STATUS_OPEN, gettext_lazy("Open")),
        (STATUS_VOTING, gettext_lazy("Voting")),
        (STATUS_FINISHED, gettext_lazy("Finished")),
    )

    name = CharField(
        max_length=NAME_MAX_LEN,
        verbose_name=gettext_lazy("Name"),
    )
    owner = ForeignKey(
        to=settings.AUTH_USER_MODEL,
        on_delete=CASCADE,
        related_name="owned_rooms",
        verbose_name=gettext_lazy("Owner"),
    )
    code = CharField(
        max_length=CODE_LENGTH,
        unique=True,
        default=generate_room_code,
        verbose_name=gettext_lazy("Code"),
    )
    status = CharField(
        max_length=STATUS_MAX_LEN,
        choices=STATUS_CHOICES,
        default=STATUS_OPEN,
        verbose_name=gettext_lazy("Status"),
    )

    class Meta:
        """Meta data of the table."""

        verbose_name = gettext_lazy("Room")
        verbose_name_plural = gettext_lazy("Rooms")
        ordering = ("-created_at",)
        indexes = [Index(fields=("status",), name="room_status_idx")]

    def __str__(self) -> str:
        return f"{self.name} ({self.code})"


class RoomMember(AbstractBaseModel):
    """User inside a room. created_at is the time of joining."""

    room = ForeignKey(
        to=Room,
        on_delete=CASCADE,
        related_name="members",
        verbose_name=gettext_lazy("Room"),
    )
    user = ForeignKey(
        to=settings.AUTH_USER_MODEL,
        on_delete=CASCADE,
        related_name="room_memberships",
        verbose_name=gettext_lazy("User"),
    )
    is_ready = BooleanField(
        default=False,
        verbose_name=gettext_lazy("Is ready"),
    )

    class Meta:
        """Meta data of the table."""

        verbose_name = gettext_lazy("Room member")
        verbose_name_plural = gettext_lazy("Room members")
        constraints = [
            UniqueConstraint(
                fields=("room", "user"),
                name="unique_room_member_pair",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.user} in {self.room}"
