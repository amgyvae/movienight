from typing import Any

from django.utils.translation import gettext_lazy
from rest_framework.permissions import BasePermission
from rest_framework.request import Request as DRFRequest
from rest_framework.views import APIView


class IsStaffOrReadOnly(BasePermission):
    """Allow reading to authenticated users and writing only to staff."""

    READ_METHODS = ("GET", "HEAD", "OPTIONS")

    message = gettext_lazy("Only staff members can change the movie catalog.")

    def has_permission(self, request: DRFRequest, view: APIView) -> bool:
        """Check the access to the endpoint before the object is loaded."""
        if not (request.user and request.user.is_authenticated):
            return False
        if request.method in self.READ_METHODS:
            return True
        return request.user.is_staff

    def has_object_permission(
        self,
        request: DRFRequest,
        view: APIView,
        obj: Any,
    ) -> bool:
        """Check the access to one catalog object."""
        if request.method in self.READ_METHODS:
            return True
        return request.user.is_staff


class CanImportMovies(BasePermission):
    """Allow importing movies from TMDB only to staff."""

    message = gettext_lazy("Only staff members can import movies from TMDB.")

    def has_permission(self, request: DRFRequest, view: APIView) -> bool:
        """Check that the user is an authenticated staff member."""
        return bool(
            request.user and request.user.is_authenticated and request.user.is_staff
        )

    def has_object_permission(
        self,
        request: DRFRequest,
        view: APIView,
        obj: Any,
    ) -> bool:
        """Check that the user is a staff member for one object."""
        return request.user.is_staff
