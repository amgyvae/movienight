from rest_framework.permissions import BasePermission
from rest_framework.request import Request
from rest_framework.views import APIView

from django.utils.translation import gettext_lazy as _

from apps.users.models import Friendship, User


class IsOwnerOrAdmin(BasePermission):
    """The object belongs to the current user, or the user is an admin."""

    def has_permission(self, request: Request, view: APIView) -> bool:
        """Only authenticated users may use the endpoint."""
        return bool(request.user and request.user.is_authenticated)

    def has_object_permission(self, request: Request, view: APIView, obj: User) -> bool:
        """Allow access to own profile; staff may access any profile."""
        return request.user.is_staff or obj == request.user


class IsFriendshipParticipant(BasePermission):
    """Only the sender or the receiver of a request may see it."""

    def has_permission(self, request: Request, view: APIView) -> bool:
        """Only authenticated users may use the endpoint."""
        return bool(request.user and request.user.is_authenticated)

    def has_object_permission(self, request: Request, view: APIView, obj: Friendship) -> bool:
        """The user must be one of the two sides of the request."""
        return request.user.pk in (obj.from_user_id, obj.to_user_id)


class IsFriendshipReceiver(BasePermission):
    """Only the receiver can accept or decline a request, while it is still pending."""

    def has_permission(self, request: Request, view: APIView) -> bool:
        """Only authenticated users may use the endpoint."""
        return bool(request.user and request.user.is_authenticated)

    def has_object_permission(self, request: Request, view: APIView, obj: Friendship) -> bool:
        """The user must be the receiver and the request must not be processed yet."""
        return obj.to_user_id == request.user.pk and obj.status == Friendship.STATUS_PENDING


class IsEmailVerified(BasePermission):
    """The user has confirmed the email address."""

    message = _('Email is not verified.')

    def has_permission(self, request: Request, view: APIView) -> bool:
        """Allow only authenticated users with a verified email."""
        user = request.user
        return bool(user and user.is_authenticated and user.is_email_verified)
