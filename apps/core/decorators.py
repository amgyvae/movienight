from functools import wraps
from typing import Callable, Type

from django.shortcuts import get_object_or_404
from rest_framework.serializers import BaseSerializer


def validate_serializer_data(serializer_class: Type[BaseSerializer], many: bool = False) -> Callable:
    """Creates a serializer from `request.data`, validates it, and passes it to the method as `serializer`.

    In the event of a validation error, DRF will automatically return a 400 response.
    """
    def decorator(method: Callable) -> Callable:
        @wraps(method)
        def wrapper(self, request, *args, **kwargs):
            serializer = serializer_class(
                data=request.data, many=many, context={'request': request, 'view': self},
            )
            serializer.is_valid(raise_exception=True)
            return method(self, request, *args, serializer=serializer, **kwargs)
        return wrapper
    return decorator


def find_queryset_object_by_query_pk(lookup_kwarg: str = 'pk', lookup_field: str = 'pk') -> Callable:
    """Retrieves an object from `self.get_queryset()` using the `pk` from the URL and passes it to the method as `obj`. 

    If the object is not found: returns a 404. Checks object-level permissions (`has_object_permission`)..
    """
    def decorator(method: Callable) -> Callable:
        @wraps(method)
        def wrapper(self, request, *args, **kwargs):
            obj = get_object_or_404(self.get_queryset(), **{lookup_field: kwargs.get(lookup_kwarg)})
            self.check_object_permissions(request, obj)
            return method(self, request, *args, obj=obj, **kwargs)
        return wrapper
    return decorator