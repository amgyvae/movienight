"""Serializers that validate the query parameters of the GET requests."""

from collections.abc import Iterable

from rest_framework.fields import BooleanField, CharField, ChoiceField, IntegerField
from rest_framework.serializers import Serializer

MAX_ID_VALUE = 2**63 - 1
SEARCH_MAX_LENGTH = 100


def id_filter() -> IntegerField:
    """Optional ?<name>=<id> parameter: a positive number that fits an id."""
    return IntegerField(required=False, min_value=1, max_value=MAX_ID_VALUE)


def number_filter(min_value: int, max_value: int) -> IntegerField:
    """Optional number parameter inside the range."""
    return IntegerField(required=False, min_value=min_value, max_value=max_value)


def choice_filter(choices: Iterable) -> ChoiceField:
    """Optional parameter with the allowed values only."""
    return ChoiceField(choices=list(choices), required=False)


def bool_filter() -> BooleanField:
    """Optional true/false parameter. A missing parameter stays None."""
    return BooleanField(required=False, allow_null=True)


class QueryFilterSerializer(Serializer):
    """Base class of the filter serializers: nothing is saved."""

    def create(self, validated_data: dict) -> dict:
        """Filters are never saved."""
        raise NotImplementedError

    def update(self, instance: object, validated_data: dict) -> object:
        """Filters are never saved."""
        raise NotImplementedError


class SearchFilterSerializer(QueryFilterSerializer):
    """?search=<text> parameter."""

    search = CharField(required=False, allow_blank=True, max_length=SEARCH_MAX_LENGTH)
