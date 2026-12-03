from typing import Any

from django.utils.translation import gettext_lazy
from rest_framework.permissions import BasePermission
from rest_framework.request import Request as DRFRequest

from apps.voting.models import Candidate, Result, Vote, VotingSession


def get_session(obj: Any) -> VotingSession:
    """Return the session of a session, a candidate or a vote."""
    if isinstance(obj, Vote):
        return obj.candidate.session
    if isinstance(obj, (Candidate, Result)):
        return obj.session
    return obj


class IsSessionMember(BasePermission):
    """Allow access only to members of the room of the session."""

    message = gettext_lazy("You are not a member of this room.")

    def has_permission(self, request: DRFRequest, view: Any) -> bool:
        """Only authenticated users can vote."""
        return bool(request.user and request.user.is_authenticated)

    def has_object_permission(self, request: DRFRequest, view: Any, obj: Any) -> bool:
        """The user is in the room of the session."""
        return get_session(obj).room.members.filter(user=request.user).exists()


class IsSessionRoomOwner(BasePermission):
    """Allow managing a session only to the owner of the room."""

    message = gettext_lazy("Only the owner of the room can do this.")

    def has_permission(self, request: DRFRequest, view: Any) -> bool:
        """Only authenticated users can own rooms."""
        return bool(request.user and request.user.is_authenticated)

    def has_object_permission(self, request: DRFRequest, view: Any, obj: Any) -> bool:
        """The user owns the room of the session."""
        return get_session(obj).room.owner_id == request.user.id


class IsVoteOwner(BasePermission):
    """Only the author can access a vote."""

    message = gettext_lazy("You cannot change this vote.")

    def has_permission(self, request: DRFRequest, view: Any) -> bool:
        """Only authenticated users can vote."""
        return bool(request.user and request.user.is_authenticated)

    def has_object_permission(self, request: DRFRequest, view: Any, obj: Vote) -> bool:
        """Only the author can access a vote."""
        return obj.user_id == request.user.id
