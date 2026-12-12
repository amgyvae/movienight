from typing import Any

from django.db.models import Q
from django.utils.translation import gettext_lazy
from rest_framework.serializers import (
    CharField,
    IntegerField,
    ListField,
    ModelSerializer,
    Serializer,
    ValidationError,
)

from apps.core.filters import QueryFilterSerializer, id_filter
from apps.core.mixins import WriteResponseMixin
from apps.rooms.models import CODE_LENGTH, Room, RoomMember
from apps.users.models import Friendship
from apps.users.serializers import UserListSerializer


# ----------------------------------------------
# RoomMember
#
class RoomMemberBaseSerializer(ModelSerializer):
    """Base serializer for RoomMember model."""

    class Meta:
        """Meta data of the Serializer."""

        model = RoomMember
        fields = "__all__"


class RoomMemberListSerializer(RoomMemberBaseSerializer):
    """Serializer for listing the members of a room."""

    user = UserListSerializer(read_only=True)

    class Meta(RoomMemberBaseSerializer.Meta):
        """Meta data of the Serializer."""

        fields = (
            "id",
            "room",
            "user",
            "is_ready",
            "created_at",
        )


class RoomMemberCreateSerializer(WriteResponseMixin, RoomMemberBaseSerializer):
    """Serializer for adding a friend to the room by its owner."""

    response_fields = ("id", "is_ready", "created_at", "updated_at")

    class Meta(RoomMemberBaseSerializer.Meta):
        """Meta data of the Serializer."""

        fields = (
            "room",
            "user",
        )

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        """The room must be open and the new member must be a friend of the owner."""
        room: Room = attrs["room"]
        owner_id: int = self.context["request"].user.id
        if room.owner_id != owner_id:
            raise ValidationError(gettext_lazy("Only the owner can add members."))
        if room.status != Room.STATUS_OPEN:
            raise ValidationError(gettext_lazy("The room is not open."))
        is_friend: bool = Friendship.objects.filter(
            Q(from_user_id=owner_id, to_user=attrs["user"])
            | Q(from_user=attrs["user"], to_user_id=owner_id),
            status=Friendship.STATUS_ACCEPTED,
        ).exists()
        if not is_friend:
            raise ValidationError(gettext_lazy("You can add only your friends."))
        if room.members.filter(user=attrs["user"]).exists():
            raise ValidationError(gettext_lazy("This user is already in the room."))
        return attrs


class RoomMemberUpdateSerializer(WriteResponseMixin, RoomMemberBaseSerializer):
    """Serializer for the ready flag of the own membership."""

    response_fields = ("id", "room", "user", "created_at", "updated_at")

    class Meta(RoomMemberBaseSerializer.Meta):
        """Meta data of the Serializer."""

        fields = ("is_ready",)


# ----------------------------------------------
# Room
#
class RoomBaseSerializer(ModelSerializer):
    """Base serializer for Room model."""

    class Meta:
        """Meta data of the Serializer."""

        model = Room
        fields = "__all__"


class RoomListSerializer(RoomBaseSerializer):
    """Serializer for listing rooms."""

    status_label = CharField(source="get_status_display", read_only=True)
    members_count = IntegerField(read_only=True)

    class Meta(RoomBaseSerializer.Meta):
        """Meta data of the Serializer."""

        fields = (
            "id",
            "name",
            "code",
            "status",
            "status_label",
            "members_count",
        )


class RoomDetailSerializer(RoomBaseSerializer):
    """Serializer for the room card with its members."""

    status_label = CharField(source="get_status_display", read_only=True)
    owner = UserListSerializer(read_only=True)
    members = RoomMemberListSerializer(many=True, read_only=True)

    class Meta(RoomBaseSerializer.Meta):
        """Meta data of the Serializer."""

        fields = (
            "id",
            "name",
            "code",
            "status",
            "status_label",
            "owner",
            "members",
            "created_at",
        )


class RoomCreateSerializer(WriteResponseMixin, RoomBaseSerializer):
    """Serializer for creating a room."""

    response_fields = ("id", "code", "status", "owner", "created_at", "updated_at")

    class Meta(RoomBaseSerializer.Meta):
        """Meta data of the Serializer."""

        fields = ("name",)


class RoomUpdateSerializer(WriteResponseMixin, RoomBaseSerializer):
    """Serializer for renaming a room."""

    response_fields = ("id", "code", "status", "owner", "created_at", "updated_at")

    class Meta(RoomBaseSerializer.Meta):
        """Meta data of the Serializer."""

        fields = ("name",)


class RoomJoinSerializer(Serializer):
    """Serializer for joining a room by its code."""

    code = CharField(min_length=CODE_LENGTH, max_length=CODE_LENGTH)

    def validate_code(self, value: str) -> str:
        """Codes are stored in upper case."""
        return value.upper()


class RoomInviteSerializer(Serializer):
    """Serializer for inviting friends to the room by email."""

    MAX_INVITES = 20

    friend_ids = ListField(
        child=IntegerField(),
        allow_empty=False,
        max_length=MAX_INVITES,
    )


class RoomMemberDetailSerializer(RoomMemberListSerializer):
    """Serializer for one object (retrieve and the answer of create/update)."""

    class Meta(RoomMemberListSerializer.Meta):
        """Meta data of the Serializer."""

        fields = (*RoomMemberListSerializer.Meta.fields, "updated_at")


class RoomJoinResultSerializer(RoomBaseSerializer):
    """Answer of the join endpoint: the room that the user has entered."""

    class Meta(RoomBaseSerializer.Meta):
        """Meta data of the Serializer."""

        fields = ("id", "name", "code", "status", "created_at")
        read_only_fields = fields


# ----------------------------------------------
# Filters of the GET requests
#
class RoomMemberFilterSerializer(QueryFilterSerializer):
    """Query parameters of the members list: ?room=<id>."""

    room = id_filter()
