import math
from typing import Any, ClassVar

from django.core.files.uploadedfile import UploadedFile
from django.utils.translation import gettext_lazy
from rest_framework import serializers

from apps.core.filters import (
    QueryFilterSerializer,
    bool_filter,
    choice_filter,
    id_filter,
)
from apps.preferences.models import (
    ImportJob,
    TasteProfile,
    UnmatchedEntry,
    UserRating,
    WatchlistItem,
)

MAX_RATING_LETTERBOXD = 5
MAX_RATING_DEFAULT = 10
MAX_IMPORT_FILE_BYTES = 5 * 1024 * 1024


class UserRatingBaseSerializer(serializers.ModelSerializer):
    """Base serializer of a user rating: model and shared read-only fields."""

    class Meta:
        """Meta data of the Serializer."""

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


class UserRatingListSerializer(UserRatingBaseSerializer):
    """Serializer for displaying ratings (GET list and retrieve)."""

    movie_title = serializers.CharField(source="movie.title", read_only=True)

    class Meta(UserRatingBaseSerializer.Meta):
        """Meta data of the Serializer."""

        fields = (*UserRatingBaseSerializer.Meta.fields, "movie_title")
        read_only_fields = fields


class UserRatingWriteMixin:
    """Validation shared by the create and update rating serializers."""

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        """Check the range, normalize the rating and forbid duplicates."""
        raw: float | None = attrs.get(
            "raw_rating", getattr(self.instance, "raw_rating", None)
        )
        source: str = attrs.get(
            "source", getattr(self.instance, "source", UserRating.SOURCE_MANUAL)
        )
        maximum = (
            MAX_RATING_LETTERBOXD
            if source == UserRating.SOURCE_LETTERBOXD
            else MAX_RATING_DEFAULT
        )
        if raw is None or not math.isfinite(raw) or not 0 <= raw <= maximum:
            raise serializers.ValidationError(
                {"raw_rating": gettext_lazy("Rating is outside the allowed range.")}
            )
        attrs["normalized_rating"] = UserRating.get_normalized_rating(raw, source)
        existing = UserRating.objects.filter(
            user=self.context["request"].user,
            movie=attrs.get("movie", getattr(self.instance, "movie", None)),
        )
        if self.instance:
            existing = existing.exclude(pk=self.instance.pk)
        if existing.exists():
            raise serializers.ValidationError(
                gettext_lazy("This movie already has a rating.")
            )
        return attrs


class UserRatingCreateSerializer(UserRatingWriteMixin, UserRatingBaseSerializer):
    """Serializer for creating a rating (POST)."""


class UserRatingUpdateSerializer(UserRatingWriteMixin, UserRatingBaseSerializer):
    """Serializer for changing a rating (PATCH): the movie cannot be changed."""

    class Meta(UserRatingBaseSerializer.Meta):
        """Meta data of the Serializer."""

        read_only_fields = (
            *UserRatingBaseSerializer.Meta.read_only_fields,
            "movie",
        )


class WatchlistItemBaseSerializer(serializers.ModelSerializer):
    """Base serializer of a watchlist item."""

    class Meta:
        """Meta data of the Serializer."""

        model = WatchlistItem
        fields = ("id", "movie", "is_watched", "created_at")
        read_only_fields = ("created_at",)
        validators = ()


class WatchlistItemListSerializer(WatchlistItemBaseSerializer):
    """Serializer for displaying watchlist items (GET list and retrieve)."""

    movie_title = serializers.CharField(source="movie.title", read_only=True)

    class Meta(WatchlistItemBaseSerializer.Meta):
        """Meta data of the Serializer."""

        fields = (*WatchlistItemBaseSerializer.Meta.fields, "movie_title")
        read_only_fields = fields


class WatchlistItemCreateSerializer(WatchlistItemBaseSerializer):
    """Serializer for adding a movie to the watchlist (POST)."""

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        """Forbid adding the same movie twice."""
        if WatchlistItem.objects.filter(
            user=self.context["request"].user, movie=attrs.get("movie")
        ).exists():
            raise serializers.ValidationError(
                gettext_lazy("This movie is already in your watchlist.")
            )
        return attrs


class WatchlistItemUpdateSerializer(WatchlistItemBaseSerializer):
    """Serializer for marking an item as watched (PATCH)."""

    class Meta(WatchlistItemBaseSerializer.Meta):
        """Meta data of the Serializer."""

        read_only_fields = (*WatchlistItemBaseSerializer.Meta.read_only_fields, "movie")


class ImportJobBaseSerializer(serializers.ModelSerializer):
    """Base serializer of an import job."""

    class Meta:
        """Meta data of the Serializer."""

        model = ImportJob
        fields = (
            "id",
            "source",
            "status",
            "total",
            "matched",
            "failed",
            "created_at",
            "updated_at",
        )
        read_only_fields = fields


class ImportJobListSerializer(ImportJobBaseSerializer):
    """Serializer for displaying import jobs (GET list and retrieve)."""

    status_label = serializers.CharField(source="get_status_display", read_only=True)

    class Meta(ImportJobBaseSerializer.Meta):
        """Meta data of the Serializer."""

        fields = (*ImportJobBaseSerializer.Meta.fields, "status_label")
        read_only_fields = fields


class ImportJobCreateSerializer(ImportJobBaseSerializer):
    """Serializer for uploading a CSV file for import (POST)."""

    class Meta(ImportJobBaseSerializer.Meta):
        """Meta data of the Serializer."""

        fields = (*ImportJobBaseSerializer.Meta.fields, "file")
        read_only_fields = tuple(
            name for name in fields if name not in ("source", "file")
        )
        extra_kwargs: ClassVar = {"file": {"write_only": True}}

    def validate_source(self, value: str) -> str:
        """Only the Letterboxd format is supported."""
        if value != UserRating.SOURCE_LETTERBOXD:
            raise serializers.ValidationError(
                gettext_lazy("Only Letterboxd CSV imports are supported.")
            )
        return value

    def validate_file(self, value: UploadedFile) -> UploadedFile:
        """Accept only a CSV file that is not bigger than the limit."""
        if (
            not value.name.lower().endswith(".csv")
            or value.size > MAX_IMPORT_FILE_BYTES
        ):
            raise serializers.ValidationError(
                gettext_lazy("Upload a CSV file of at most 5 MB.")
            )
        return value


class UnmatchedEntrySerializer(serializers.ModelSerializer):
    """Serializer for displaying CSV rows without a matching movie."""

    class Meta:
        """Meta data of the Serializer."""

        model = UnmatchedEntry
        fields = ("id", "title", "year", "raw_rating", "reason", "resolved_movie")
        read_only_fields = fields


class TasteProfileBaseSerializer(serializers.ModelSerializer):
    """Base serializer of a taste profile entry."""

    class Meta:
        """Meta data of the Serializer."""

        model = TasteProfile
        fields = ("id", "genre", "person", "weight")


class TasteProfileListSerializer(TasteProfileBaseSerializer):
    """Serializer for displaying taste profile entries (GET)."""

    genre_name = serializers.CharField(
        source="genre.name", read_only=True, allow_null=True
    )
    person_name = serializers.CharField(
        source="person.name", read_only=True, allow_null=True
    )

    class Meta(TasteProfileBaseSerializer.Meta):
        """Meta data of the Serializer."""

        fields = (*TasteProfileBaseSerializer.Meta.fields, "genre_name", "person_name")
        read_only_fields = fields


class TasteProfileWriteMixin:
    """Validation shared by the create and update taste profile serializers."""

    def validate_weight(self, value: float) -> float:
        """The weight must be a finite number."""
        if not math.isfinite(value):
            raise serializers.ValidationError(
                gettext_lazy("Rating is outside the allowed range.")
            )
        return value

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        """Exactly one of genre or person must be selected."""
        genre = attrs.get("genre", getattr(self.instance, "genre", None))
        person = attrs.get("person", getattr(self.instance, "person", None))
        if bool(genre) == bool(person):
            raise serializers.ValidationError(
                gettext_lazy("Select exactly one genre or person.")
            )
        return attrs


class TasteProfileCreateSerializer(TasteProfileWriteMixin, TasteProfileBaseSerializer):
    """Serializer for creating a taste profile entry (POST)."""


class TasteProfileUpdateSerializer(TasteProfileWriteMixin, TasteProfileBaseSerializer):
    """Serializer for changing a taste profile entry (PATCH)."""


class UserRatingDetailSerializer(UserRatingListSerializer):
    """Serializer for one object (retrieve and the answer of create/update)."""

    movie_year = serializers.ReadOnlyField(source="movie.year")

    class Meta(UserRatingListSerializer.Meta):
        """Meta data of the Serializer."""

        fields = (*UserRatingListSerializer.Meta.fields, "movie_year")
        read_only_fields = fields


class WatchlistItemDetailSerializer(WatchlistItemListSerializer):
    """Serializer for one object (retrieve and the answer of create/update)."""

    movie_year = serializers.ReadOnlyField(source="movie.year")

    class Meta(WatchlistItemListSerializer.Meta):
        """Meta data of the Serializer."""

        fields = (*WatchlistItemListSerializer.Meta.fields, "updated_at", "movie_year")
        read_only_fields = fields


class ImportJobDetailSerializer(ImportJobListSerializer):
    """Serializer for one object (retrieve and the answer of create/update)."""

    unmatched_count = serializers.SerializerMethodField()

    def get_unmatched_count(self, job: ImportJob) -> int:
        """Number of rows that were not matched to a movie yet."""
        return job.unmatched_entries.filter(resolved_movie__isnull=True).count()

    class Meta(ImportJobListSerializer.Meta):
        """Meta data of the Serializer."""

        fields = (*ImportJobListSerializer.Meta.fields, "unmatched_count")
        read_only_fields = fields


class TasteProfileDetailSerializer(TasteProfileListSerializer):
    """Serializer for one object (retrieve and the answer of create/update)."""

    class Meta(TasteProfileListSerializer.Meta):
        """Meta data of the Serializer."""

        fields = (*TasteProfileListSerializer.Meta.fields, "created_at", "updated_at")
        read_only_fields = fields


class ImportJobStatusSerializer(ImportJobBaseSerializer):
    """Answer of the retry and cancel endpoints: the new state of the import."""

    class Meta(ImportJobBaseSerializer.Meta):
        """Meta data of the Serializer."""

        fields = ("id", "status", "total", "matched", "failed", "updated_at")
        read_only_fields = fields


# ----------------------------------------------
# Filters of the GET requests
#
class UserRatingFilterSerializer(QueryFilterSerializer):
    """Query parameters of the ratings list: ?source=, ?movie=<id>."""

    source = choice_filter(value for value, _ in UserRating.SOURCE_CHOICES)
    movie = id_filter()


class WatchlistItemFilterSerializer(QueryFilterSerializer):
    """Query parameters of the watchlist: ?is_watched=true|false, ?movie=<id>."""

    is_watched = bool_filter()
    movie = id_filter()


class ImportJobFilterSerializer(QueryFilterSerializer):
    """Query parameter of the imports list: ?status=."""

    status = choice_filter(value for value, _ in ImportJob.STATUS_CHOICES)


class TasteProfileFilterSerializer(QueryFilterSerializer):
    """Query parameter of the taste profile: ?kind=genre|person."""

    kind = choice_filter(("genre", "person"))
