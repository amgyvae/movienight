from typing import Any

from django.utils.translation import gettext_lazy
from rest_framework.permissions import BasePermission
from rest_framework.request import Request as DRFRequest

from apps.users.models import Friendship, User


class IsUserOwnerOrAdmin(BasePermission):
    """Allow changing a user only to this user or to staff."""

    message = gettext_lazy("You can change only your own account.")

    def has_permission(self, request: DRFRequest, view: Any) -> bool:
        """Only authenticated users can work with accounts."""
        return bool(request.user and request.user.is_authenticated)

    def has_object_permission(self, request: DRFRequest, view: Any, obj: User) -> bool:
        """The user is the owner of the account or staff."""
        return obj.id == request.user.id or request.user.is_staff


class IsEmailVerified(BasePermission):
    """Allow the action only to users with a verified email."""

    message = gettext_lazy("Verify your email first.")

    def has_permission(self, request: DRFRequest, view: Any) -> bool:
        """The user is authenticated and the email is verified."""
        user: User = request.user
        return bool(user and user.is_authenticated and user.is_email_verified)

    def has_object_permission(self, request: DRFRequest, view: Any, obj: Any) -> bool:
        """The same rule for one object."""
        return request.user.is_email_verified


class IsFriendshipParticipant(BasePermission):
    """Allow access to a friend request only to its sender and receiver."""

    message = gettext_lazy("This friend request is not yours.")

    def has_permission(self, request: DRFRequest, view: Any) -> bool:
        """Only authenticated users can work with friend requests."""
        return bool(request.user and request.user.is_authenticated)

    def has_object_permission(
        self,
        request: DRFRequest,
        view: Any,
        obj: Friendship,
    ) -> bool:
        """The user is the sender or the receiver."""
        return request.user.id in (obj.from_user_id, obj.to_user_id)


class IsFriendshipReceiver(BasePermission):
    """Allow answering a friend request only to its receiver."""

    message = gettext_lazy("Only the receiver can answer a pending friend request.")

    def has_permission(self, request: DRFRequest, view: Any) -> bool:
        """Only authenticated users can answer friend requests."""
        return bool(request.user and request.user.is_authenticated)

    def has_object_permission(
        self,
        request: DRFRequest,
        view: Any,
        obj: Friendship,
    ) -> bool:
        """The user is the receiver and the request is still pending."""
        return (
            obj.to_user_id == request.user.id
            and obj.status == Friendship.STATUS_PENDING
        )
