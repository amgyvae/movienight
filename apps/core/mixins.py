from typing import Any

from rest_framework.pagination import BasePagination
from rest_framework.request import Request as DRFRequest
from rest_framework.response import Response as DRFResponse
from rest_framework.serializers import Serializer
from rest_framework.status import HTTP_200_OK


class DRFResponseMixin:
    """Mixin that builds a DRF response with a serializer and a paginator."""

    def get_drf_response(
        self,
        request: DRFRequest,
        data: Any,
        serializer_class: type[Serializer],
        many: bool = False,
        paginator: BasePagination | None = None,
        status_code: int = HTTP_200_OK,
    ) -> DRFResponse:
        """Serialize the data and return the response."""
        context: dict[str, Any] = {"request": request}
        if paginator and many:
            page: list = paginator.paginate_queryset(
                queryset=data,
                request=request,
                view=self,
            )
            serializer: Serializer = serializer_class(page, many=True, context=context)
            return paginator.get_paginated_response(serializer.data)

        serializer = serializer_class(data, many=many, context=context)
        return DRFResponse(data=serializer.data, status=status_code)


class WriteResponseMixin:
    """Let a Create/Update serializer build the answer of its own endpoint.

    The serializer reads the validated fields and also shows the read-only
    ``response_fields`` (id, timestamps, ...), so a POST or PATCH answer does
    not need the serializer of a GET endpoint.
    """

    response_fields: tuple[str, ...] = ("id", "created_at", "updated_at")

    def get_field_names(self, declared_fields: dict, info: Any) -> list[str]:
        """Add the read-only response fields to the writable ones."""
        names: list[str] = list(super().get_field_names(declared_fields, info))
        self.extra_response_names: list[str] = [
            name for name in self.response_fields if name not in names
        ]
        return names + self.extra_response_names

    def get_extra_kwargs(self) -> dict[str, Any]:
        """The added response fields can never be written by the client."""
        kwargs: dict[str, Any] = super().get_extra_kwargs()
        for name in getattr(self, "extra_response_names", ()):
            kwargs.setdefault(name, {})["read_only"] = True
        return kwargs
