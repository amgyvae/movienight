from typing import Any, Optional, Type

from rest_framework import status
from rest_framework.pagination import BasePagination
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.serializers import Serializer


class DRFResponseMixin:
    """A unified response format for all ViewSets."""

    def success_response(self, data: Any = None, code: int = status.HTTP_200_OK) -> Response:
        return Response(data, status=code)

    def created_response(self, data: Any = None) -> Response:
        return Response(data, status=status.HTTP_201_CREATED)

    def no_content_response(self) -> Response:
        return Response(status=status.HTTP_204_NO_CONTENT)

    def error_response(self, detail: str, code: int = status.HTTP_400_BAD_REQUEST,
                       errors: Any = None) -> Response:
        body = {'detail': str(detail)}
        if errors is not None:
            body['errors'] = errors
        return Response(body, status=code)

    def get_drf_response(
        self,
        request: Request,
        data: Any,
        serializer_class: Type[Serializer],
        many: bool = False,
        paginator: Optional[BasePagination] = None,
        status_code: int = status.HTTP_200_OK,
    ) -> Response:
        """Serialize the data and return the response (with pages if paginator)."""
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
        return Response(data=serializer.data, status=status_code)