from django.contrib.admin import ModelAdmin, TabularInline, action, display, register
from django.db.models import QuerySet
from django.http import HttpRequest
from django.utils.safestring import SafeString
from django.utils.translation import gettext_lazy

from apps.core.admin_utils import progress_bar, status_label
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
        "status_label",
        "progress",
        "total",
        "matched",
        "failed",
        "created_at",
    )
    actions = ("cancel_jobs",)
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

    @display(description=gettext_lazy("Status"), ordering="status")
    def status_label(self, obj: ImportJob) -> SafeString:
        """Colored status of the import."""
        return status_label(obj.status, obj.get_status_display())

    @display(description=gettext_lazy("Progress"))
    def progress(self, obj: ImportJob) -> SafeString:
        """Share of the rows that are already processed."""
        return progress_bar(obj.matched + obj.failed, obj.total)

    @action(description=gettext_lazy("Cancel selected waiting imports"))
    def cancel_jobs(self, request: HttpRequest, queryset: QuerySet[ImportJob]) -> None:
        """Cancel the imports that did not start yet."""
        count: int = queryset.filter(status=ImportJob.STATUS_PENDING).update(
            status=ImportJob.STATUS_CANCELLED
        )
        self.message_user(
            request, gettext_lazy("Imports cancelled: %(count)s") % {"count": count}
        )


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
