from collections.abc import Callable
from functools import wraps
from typing import Any

from django.db.models import Manager, Model, QuerySet
from django.utils.translation import gettext
from rest_framework.request import Request as DRFRequest
from rest_framework.response import Response as DRFResponse
from rest_framework.serializers import Serializer
from rest_framework.status import HTTP_400_BAD_REQUEST, HTTP_404_NOT_FOUND

from apps.core.utils import is_valid_id

WRITE_METHODS = ("POST", "PUT", "PATCH")


def validate_serializer_data(
    serializer_class: type[Serializer],
    many: bool = False,
) -> Callable:
    """Validate the request data with the serializer or return 400."""

    def decorator(func: Callable) -> Callable:
        """Wrap the view method."""

        @wraps(func)
        def wrapper(
            self: Any,
            request: DRFRequest,
            *args: Any,
            **kwargs: Any,
        ) -> DRFResponse:
            """Validate the data and pass the serializer to the view."""
            if request.method in WRITE_METHODS:
                data: Any = request.data
            else:
                data = request.query_params

            serializer: Serializer = serializer_class(
                instance=kwargs.get("object"),
                data=data,
                context={"request": request},
                many=many,
                partial=request.method == "PATCH",
            )
            if not serializer.is_valid():
                return DRFResponse(
                    data=serializer.errors,
                    status=HTTP_400_BAD_REQUEST,
                )
            kwargs["serializer"] = serializer
            kwargs["validated_data"] = serializer.validated_data
            return func(self, request, *args, **kwargs)

        return wrapper

    return decorator


def find_queryset_object_by_query_pk(
    queryset: QuerySet[Model] | Manager[Model],
    entity_name: str,
    owner_field: str | None = None,
) -> Callable:
    """Find the object by the pk from the URL or return 400/404.

    With ``owner_field`` only the objects of the current user are searched,
    so the objects of other users are answered with 404.
    """

    def decorator(func: Callable) -> Callable:
        """Wrap the view method."""

        @wraps(func)
        def wrapper(
            self: Any,
            request: DRFRequest,
            *args: Any,
            **kwargs: Any,
        ) -> DRFResponse:
            """Put the found object into kwargs["object"]."""
            pk: str | None = kwargs.get("pk")
            if not pk or not is_valid_id(pk):
                return DRFResponse(
                    data={
                        "detail": gettext("%(entity)s ID must be a number.")
                        % {"entity": entity_name}
                    },
                    status=HTTP_400_BAD_REQUEST,
                )
            try:
                found: QuerySet[Model] | Manager[Model] = queryset
                if owner_field:
                    found = found.filter(**{owner_field: request.user})
                kwargs["object"] = found.get(pk=pk)
            except queryset.model.DoesNotExist:
                return DRFResponse(
                    data={
                        "detail": gettext(
                            "%(entity)s with ID %(pk)s has not been found."
                        )
                        % {"entity": entity_name, "pk": pk}
                    },
                    status=HTTP_404_NOT_FOUND,
                )
            return func(self, request, *args, **kwargs)

        return wrapper

    return decorator
