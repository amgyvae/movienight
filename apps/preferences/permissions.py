from django.db.models import Model
from django.utils.translation import gettext_lazy as _
from rest_framework.permissions import SAFE_METHODS, BasePermission
from rest_framework.request import Request
from rest_framework.views import APIView

from apps.preferences.models import ImportJob


class IsOwner(BasePermission):
    """Only authenticated owners can access their own objects."""

    message = _("You can access only your own preferences.")

    def has_permission(self, request: Request, view: APIView) -> bool:
        """The user must be authenticated."""
        return bool(request.user and request.user.is_authenticated)

    def has_object_permission(
        self, request: Request, view: APIView, obj: Model
    ) -> bool:
        """The object must belong to the user."""
        owner_id = obj.job.user_id if hasattr(obj, "job") else obj.user_id
        return owner_id == request.user.pk


class ImportJobEditable(IsOwner):
    """Retry and cancel are allowed only in the suitable import status."""

    message = _("This import cannot be edited in its current state.")

    def has_object_permission(
        self, request: Request, view: APIView, obj: ImportJob
    ) -> bool:
        """Check the owner and the status of the import for the action."""
        if not super().has_object_permission(request, view, obj):
            return False
        if request.method in SAFE_METHODS:
            return True
        if view.action == "retry":
            return obj.status in (ImportJob.STATUS_FAILED, ImportJob.STATUS_CANCELLED)
        if view.action == "cancel":
            return obj.status in (ImportJob.STATUS_PENDING, ImportJob.STATUS_PROCESSING)
        return False


class IsAdminOrSystemWrite(BasePermission):
    """HTTP writes require staff; trusted Celery code writes through the ORM."""

    message = _("Only administrators can write taste profiles.")

    def has_permission(self, request: Request, view: APIView) -> bool:
        """Reading is open to owners; writing only to staff."""
        return bool(
            request.user
            and request.user.is_authenticated
            and (request.method in SAFE_METHODS or request.user.is_staff)
        )
