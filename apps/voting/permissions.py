from django.utils import timezone
from django.utils.translation import gettext_lazy as _
from rest_framework.permissions import SAFE_METHODS, BasePermission

from apps.voting.models import Candidate, Result, Vote, VotingSession


def get_session(obj):
    if isinstance(obj, Vote):
        return obj.candidate.session
    if isinstance(obj, Candidate):
        return obj.session
    if isinstance(obj, Result):
        return obj.session
    return obj


class IsSessionParticipant(BasePermission):
    message = _("You are not a member of this room.")

    def has_permission(self, request, view):
        return bool(request.user and request.user.is_authenticated)

    def has_object_permission(self, request, view, obj):
        session = get_session(obj)
        if request.user.is_staff:
            return True
        return (
            session.room.owner_id == request.user.pk
            or session.room.members.filter(user=request.user).exists()
        )


class CanVote(BasePermission):
    message = _("You cannot change this vote.")

    def has_permission(self, request, view):
        return bool(request.user and request.user.is_authenticated)

    def has_object_permission(self, request, view, obj):
        session = get_session(obj)
        is_owner = not isinstance(obj, Vote) or obj.user_id == request.user.pk
        return (
            is_owner
            and session.status == VotingSession.STATUS_ACTIVE
            and session.expires_at > timezone.now()
        )


class IsRoomOwnerOrAdmin(BasePermission):
    message = _("Only the room owner or an administrator can do this.")

    def has_permission(self, request, view):
        return bool(request.user and request.user.is_authenticated)

    def has_object_permission(self, request, view, obj):
        if request.user.is_staff:
            return True
        return get_session(obj).room.owner_id == request.user.pk


class ResultReadOnly(BasePermission):
    message = _("Results can only be changed by an administrator.")

    def has_permission(self, request, view):
        return bool(request.user and request.user.is_authenticated)

    def has_object_permission(self, request, view, obj):
        if request.method not in SAFE_METHODS:
            return bool(request.user.is_staff)
        if request.user.is_staff:
            return True
        session = get_session(obj)
        return (
            session.room.owner_id == request.user.pk
            or session.room.members.filter(user=request.user).exists()
        )
