from typing import Any

from django.utils.translation import gettext_lazy
from rest_framework.permissions import BasePermission
from rest_framework.request import Request as DRFRequest

from apps.rooms.models import Room, RoomMember


def get_room(obj: Any) -> Room:
    """The object is a room or a member of a room."""
    return obj.room if isinstance(obj, RoomMember) else obj


class IsRoomMember(BasePermission):
    """Allow access to a room only to its members."""

    message = gettext_lazy("You are not a member of this room.")

    def has_permission(self, request: DRFRequest, view: Any) -> bool:
        """Only authenticated users can work with rooms."""
        return bool(request.user and request.user.is_authenticated)

    def has_object_permission(self, request: DRFRequest, view: Any, obj: Room) -> bool:
        """The user is in the room."""
        return obj.members.filter(user=request.user).exists()


class IsRoomOwner(BasePermission):
    """Allow managing a room only to its owner."""

    message = gettext_lazy("Only the owner of the room can do this.")

    def has_permission(self, request: DRFRequest, view: Any) -> bool:
        """Only authenticated users can own rooms."""
        return bool(request.user and request.user.is_authenticated)

    def has_object_permission(self, request: DRFRequest, view: Any, obj: Any) -> bool:
        """The user is the owner of the room (obj is a room or a member)."""
        return get_room(obj).owner_id == request.user.id


class CanJoinRoom(BasePermission):
    """Join a room only with a confirmed email and own movie ratings."""

    message = gettext_lazy(
        "Confirm your email and add movie ratings before joining a room."
    )

    def has_permission(self, request: DRFRequest, view: Any) -> bool:
        """Without ratings there is nothing to compare in the voting."""
        if not (request.user and request.user.is_authenticated):
            return False
        return request.user.is_email_verified and request.user.ratings.exists()

    def has_object_permission(self, request: DRFRequest, view: Any, obj: Any) -> bool:
        """Everything is checked in has_permission."""
        return True


class IsRoomOpen(BasePermission):
    """Members of a room change only while the room is open."""

    message = gettext_lazy("The room is not open.")

    def has_permission(self, request: DRFRequest, view: Any) -> bool:
        """Nothing to check before the room is found."""
        return True

    def has_object_permission(self, request: DRFRequest, view: Any, obj: Any) -> bool:
        """The room (or the room of the member) is open."""
        return get_room(obj).status == Room.STATUS_OPEN


class IsOwnMembership(BasePermission):
    """A member changes only own membership."""

    message = gettext_lazy("You cannot change this membership.")

    def has_permission(self, request: DRFRequest, view: Any) -> bool:
        """Only authenticated users can work with memberships."""
        return bool(request.user and request.user.is_authenticated)

    def has_object_permission(
        self,
        request: DRFRequest,
        view: Any,
        obj: RoomMember,
    ) -> bool:
        """It is my membership."""
        return obj.user_id == request.user.id
