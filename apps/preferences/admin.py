from django.contrib.admin import ModelAdmin, TabularInline, register

from apps.preferences.models import (
    ImportJob,
    TasteProfile,
    UnmatchedEntry,
    UserRating,
    WatchlistItem,
)


@register(UserRating)
class UserRatingAdmin(ModelAdmin):
    """UserRating model admin configuration class."""

    list_display = (
        "id",
        "user",
        "movie",
        "raw_rating",
        "normalized_rating",
        "source",
        "watched_at",
    )
    list_filter = ("source",)
    search_fields = (
        "user__username",
        "movie__title",
    )
    list_select_related = (
        "user",
        "movie",
    )
    readonly_fields = (
        "created_at",
        "updated_at",
    )


class UnmatchedEntryInline(TabularInline):
    """Unmatched rows shown inside the import page."""

    model = UnmatchedEntry
    extra = 0
    fields = (
        "title",
        "year",
        "raw_rating",
        "reason",
        "resolved_movie",
    )


@register(ImportJob)
class ImportJobAdmin(ModelAdmin):
    """ImportJob model admin configuration class."""

    list_display = (
        "id",
        "user",
        "source",
        "status",
        "total",
        "matched",
        "failed",
        "created_at",
    )
    list_filter = (
        "status",
        "source",
    )
    search_fields = ("user__username",)
    list_select_related = ("user",)
    readonly_fields = (
        "total",
        "matched",
        "failed",
        "created_at",
        "updated_at",
    )
    inlines = (UnmatchedEntryInline,)


@register(UnmatchedEntry)
class UnmatchedEntryAdmin(ModelAdmin):
    """UnmatchedEntry model admin configuration class."""

    list_display = (
        "id",
        "title",
        "year",
        "raw_rating",
        "reason",
        "resolved_movie",
        "job",
    )
    search_fields = ("title",)
    list_select_related = (
        "resolved_movie",
        "job",
    )


@register(TasteProfile)
class TasteProfileAdmin(ModelAdmin):
    """TasteProfile model admin configuration class."""

    list_display = (
        "id",
        "user",
        "genre",
        "person",
        "weight",
    )
    list_filter = ("genre",)
    search_fields = ("user__username",)
    list_select_related = (
        "user",
        "genre",
        "person",
    )


@register(WatchlistItem)
class WatchlistItemAdmin(ModelAdmin):
    """WatchlistItem model admin configuration class."""

    list_display = (
        "id",
        "user",
        "movie",
        "is_watched",
        "created_at",
    )
    list_filter = ("is_watched",)
    search_fields = (
        "user__username",
        "movie__title",
    )
    list_select_related = (
        "user",
        "movie",
    )
