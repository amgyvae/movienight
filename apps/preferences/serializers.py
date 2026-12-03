import math
from typing import ClassVar

from django.utils.translation import gettext_lazy as _
from rest_framework import serializers

from apps.preferences.models import (
    ImportJob,
    TasteProfile,
    UnmatchedEntry,
    UserRating,
    WatchlistItem,
)


class UserRatingSerializer(serializers.ModelSerializer):
    class Meta:
        model = UserRating
        fields = (
            "id",
            "movie",
            "raw_rating",
            "normalized_rating",
            "source",
            "watched_at",
            "review",
            "created_at",
            "updated_at",
        )
        read_only_fields = ("normalized_rating", "created_at", "updated_at")
        validators = ()

    def validate(self, attrs):
        raw = attrs.get("raw_rating", getattr(self.instance, "raw_rating", None))
        source = attrs.get("source", getattr(self.instance, "source", "manual"))
        maximum = 5 if source == UserRating.SOURCE_LETTERBOXD else 10
        if raw is None or not math.isfinite(raw) or not 0 <= raw <= maximum:
            raise serializers.ValidationError(
                {"raw_rating": _("Rating is outside the allowed range.")}
            )
        attrs["normalized_rating"] = UserRating.get_normalized_rating(raw, source)
        existing = UserRating.objects.filter(
            user=self.context["request"].user,
            movie=attrs.get("movie", getattr(self.instance, "movie", None)),
        )
        if self.instance:
            existing = existing.exclude(pk=self.instance.pk)
        if existing.exists():
            raise serializers.ValidationError(_("This movie already has a rating."))
        return attrs


class WatchlistItemSerializer(serializers.ModelSerializer):
    class Meta:
        model = WatchlistItem
        fields = ("id", "movie", "is_watched", "created_at")
        read_only_fields = ("created_at",)
        validators = ()

    def validate(self, attrs):
        existing = WatchlistItem.objects.filter(
            user=self.context["request"].user,
            movie=attrs.get("movie", getattr(self.instance, "movie", None)),
        )
        if self.instance:
            existing = existing.exclude(pk=self.instance.pk)
        if existing.exists():
            raise serializers.ValidationError(
                _("This movie is already in your watchlist.")
            )
        return attrs


class ImportJobSerializer(serializers.ModelSerializer):
    class Meta:
        model = ImportJob
        fields = (
            "id",
            "source",
            "file",
            "status",
            "total",
            "matched",
            "failed",
            "created_at",
            "updated_at",
        )
        read_only_fields = (
            "status",
            "total",
            "matched",
            "failed",
            "created_at",
            "updated_at",
        )
        extra_kwargs: ClassVar = {"file": {"write_only": True}}

    def validate_source(self, value):
        if value != UserRating.SOURCE_LETTERBOXD:
            raise serializers.ValidationError(
                _("Only Letterboxd CSV imports are supported.")
            )
        return value

    def validate_file(self, value):
        if not value.name.lower().endswith(".csv") or value.size > 5 * 1024 * 1024:
            raise serializers.ValidationError(_("Upload a CSV file of at most 5 MB."))
        return value


class UnmatchedEntrySerializer(serializers.ModelSerializer):
    class Meta:
        model = UnmatchedEntry
        fields = ("id", "title", "year", "raw_rating", "reason", "resolved_movie")
        read_only_fields = fields


class TasteProfileSerializer(serializers.ModelSerializer):
    class Meta:
        model = TasteProfile
        fields = ("id", "genre", "person", "weight")

    def validate_weight(self, value):
        if not math.isfinite(value):
            raise serializers.ValidationError(_("Rating is outside the allowed range."))
        return value

    def validate(self, attrs):
        genre = attrs.get("genre", getattr(self.instance, "genre", None))
        person = attrs.get("person", getattr(self.instance, "person", None))
        if bool(genre) == bool(person):
            raise serializers.ValidationError(_("Select exactly one genre or person."))
        return attrs
