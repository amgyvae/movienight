from typing import Any

from rest_framework import status
from rest_framework.response import Response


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