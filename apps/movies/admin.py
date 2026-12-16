from django.contrib.admin import ModelAdmin, TabularInline, display, register
from django.db.models import Avg, Count, QuerySet
from django.http import HttpRequest
from django.utils.html import format_html
from django.utils.translation import gettext, gettext_lazy

from apps.movies.models import Genre, Movie, MovieCredit, Person


@register(Genre)
class GenreAdmin(ModelAdmin):
    """Genre model admin configuration class."""

    list_display = (
        "id",
        "name",
        "name_ru",
        "name_kk",
        "tmdb_id",
    )
    search_fields = (
        "name",
        "name_ru",
        "name_kk",
    )
    readonly_fields = (
        "created_at",
        "updated_at",
    )
    fieldsets = (
        (
            gettext_lazy("General information"),
            {"fields": ("tmdb_id",)},
        ),
        (
            gettext_lazy("Translations"),
            {"fields": ("name", "name_ru", "name_kk")},
        ),
        (
            gettext_lazy("Date and time information"),
            {"fields": ("created_at", "updated_at")},
        ),
    )


@register(Person)
class PersonAdmin(ModelAdmin):
    """Person model admin configuration class."""

    list_display = (
        "id",
        "name",
        "known_for",
        "tmdb_id",
    )
    list_filter = ("known_for",)
    search_fields = ("name",)
    readonly_fields = (
        "created_at",
        "updated_at",
    )


class MovieCreditInline(TabularInline):
    """Movie credits shown inside the movie page."""

    model = MovieCredit
    extra = 1
    fields = (
        "person",
        "role",
        "order",
    )


@register(Movie)
class MovieAdmin(ModelAdmin):
    """Movie model admin configuration class."""

    list_display = (
        "id",
        "title",
        "year",
        "poster_preview",
        "tmdb_rating",
        "ratings_total",
        "average_rating",
        "popularity",
    )
    list_display_links = (
        "id",
        "title",
    )
    list_filter = (
        "year",
        "genres",
    )
    search_fields = (
        "title",
        "title_ru",
        "title_kk",
        "original_title",
    )
    filter_horizontal = ("genres",)
    readonly_fields = (
        "poster_preview",
        "created_at",
        "updated_at",
    )
    inlines = (MovieCreditInline,)
    list_per_page = 50
    fieldsets = (
        (
            gettext_lazy("General information"),
            {
                "fields": (
                    "tmdb_id",
                    "original_title",
                    ("year", "runtime"),
                    "genres",
                )
            },
        ),
        (
            gettext_lazy("Translations"),
            {
                "fields": (
                    "title",
                    "title_ru",
                    "title_kk",
                    "overview",
                    "overview_ru",
                    "overview_kk",
                )
            },
        ),
        (
            gettext_lazy("Rating and poster"),
            {
                "fields": (
                    ("tmdb_rating", "popularity"),
                    "poster_path",
                    "poster_preview",
                )
            },
        ),
        (
            gettext_lazy("Date and time information"),
            {"fields": ("created_at", "updated_at")},
        ),
    )

    def get_queryset(self, request: HttpRequest) -> QuerySet[Movie]:
        """Count the ratings in the same query as the movies."""
        return (
            super()
            .get_queryset(request)
            .annotate(
                ratings_total=Count("ratings"),
                average=Avg("ratings__normalized_rating"),
            )
        )

    @display(description=gettext_lazy("Ratings"), ordering="ratings_total")
    def ratings_total(self, obj: Movie) -> int:
        """Number of the user ratings of the movie."""
        return obj.ratings_total

    @display(description=gettext_lazy("Average rating"), ordering="average")
    def average_rating(self, obj: Movie) -> str:
        """Average of the user ratings."""
        return f"{obj.average:.1f}" if obj.average is not None else "-"

    @display(description=gettext_lazy("Poster"))
    def poster_preview(self, obj: Movie) -> str:
        """Return the poster image as HTML or a placeholder text."""
        if not obj.full_poster_url:
            return gettext("No poster")
        return format_html('<img src="{}" height="60"/>', obj.full_poster_url)


@register(MovieCredit)
class MovieCreditAdmin(ModelAdmin):
    """MovieCredit model admin configuration class."""

    list_display = (
        "id",
        "movie",
        "person",
        "role",
        "order",
    )
    list_filter = ("role",)
    search_fields = (
        "movie__title",
        "person__name",
    )
    list_select_related = (
        "movie",
        "person",
    )
