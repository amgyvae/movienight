from typing import ClassVar

from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db.models import (
    CASCADE,
    PROTECT,
    SET_NULL,
    BooleanField,
    CharField,
    CheckConstraint,
    DateField,
    FileField,
    FloatField,
    ForeignKey,
    PositiveIntegerField,
    Q,
    TextField,
    UniqueConstraint,
)
from django.utils.translation import gettext_lazy

from apps.core.models import AbstractBaseModel
from apps.movies.models import Genre, Movie, Person


class UserRating(AbstractBaseModel):
    """Rating of a movie by a user. normalized_rating is always from 0 to 10."""

    SOURCE_MAX_LEN = 20
    SOURCE_LETTERBOXD = "letterboxd"
    SOURCE_MANUAL = "manual"
    SOURCE_CHOICES = (
        (SOURCE_LETTERBOXD, gettext_lazy("Letterboxd")),
        (SOURCE_MANUAL, gettext_lazy("Manual")),
    )
    MIN_RATING = 0.0
    MAX_RATING = 10.0
    LETTERBOXD_SCALE = 2  # Letterboxd uses stars from 0.5 to 5

    user = ForeignKey(
        to=settings.AUTH_USER_MODEL,
        on_delete=CASCADE,
        related_name="ratings",
        verbose_name=gettext_lazy("User"),
    )
    movie = ForeignKey(
        to=Movie,
        on_delete=PROTECT,
        related_name="ratings",
        verbose_name=gettext_lazy("Movie"),
    )
    raw_rating = FloatField(
        verbose_name=gettext_lazy("Raw rating"),
    )
    normalized_rating = FloatField(
        validators=[
            MinValueValidator(MIN_RATING),
            MaxValueValidator(MAX_RATING),
        ],
        verbose_name=gettext_lazy("Normalized rating"),
    )
    source = CharField(
        max_length=SOURCE_MAX_LEN,
        choices=SOURCE_CHOICES,
        default=SOURCE_MANUAL,
        verbose_name=gettext_lazy("Source"),
    )
    watched_at = DateField(
        null=True,
        blank=True,
        verbose_name=gettext_lazy("Watched at"),
    )
    review = TextField(
        blank=True,
        default="",
        verbose_name=gettext_lazy("Review"),
    )

    class Meta:
        """Meta data of the table."""

        verbose_name = gettext_lazy("User rating")
        verbose_name_plural = gettext_lazy("User ratings")
        constraints: ClassVar = [
            UniqueConstraint(
                fields=("user", "movie"),
                name="unique_user_movie_rating",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.user} - {self.movie}: {self.normalized_rating}"

    @classmethod
    def get_normalized_rating(cls, raw_rating: float, source: str) -> float:
        """Convert the rating of the source to the scale from 0 to 10."""
        if source == cls.SOURCE_LETTERBOXD:
            return raw_rating * cls.LETTERBOXD_SCALE
        return raw_rating


class ImportJob(AbstractBaseModel):
    """Upload of a ratings file that is processed by Celery."""

    STATUS_MAX_LEN = 20
    STATUS_PENDING = "pending"
    STATUS_PROCESSING = "processing"
    STATUS_COMPLETED = "completed"
    STATUS_FAILED = "failed"
    STATUS_CANCELLED = "cancelled"
    STATUS_CHOICES = (
        (STATUS_PENDING, gettext_lazy("Pending")),
        (STATUS_PROCESSING, gettext_lazy("Processing")),
        (STATUS_COMPLETED, gettext_lazy("Completed")),
        (STATUS_FAILED, gettext_lazy("Failed")),
        (STATUS_CANCELLED, gettext_lazy("Cancelled")),
    )

    user = ForeignKey(
        to=settings.AUTH_USER_MODEL,
        on_delete=CASCADE,
        related_name="import_jobs",
        verbose_name=gettext_lazy("User"),
    )
    source = CharField(
        max_length=UserRating.SOURCE_MAX_LEN,
        choices=UserRating.SOURCE_CHOICES,
        default=UserRating.SOURCE_LETTERBOXD,
        verbose_name=gettext_lazy("Source"),
    )
    file = FileField(
        upload_to="imports/",
        verbose_name=gettext_lazy("File"),
    )
    status = CharField(
        max_length=STATUS_MAX_LEN,
        choices=STATUS_CHOICES,
        default=STATUS_PENDING,
        verbose_name=gettext_lazy("Status"),
    )
    total = PositiveIntegerField(
        default=0,
        verbose_name=gettext_lazy("Total rows"),
    )
    matched = PositiveIntegerField(
        default=0,
        verbose_name=gettext_lazy("Matched rows"),
    )
    failed = PositiveIntegerField(
        default=0,
        verbose_name=gettext_lazy("Failed rows"),
    )

    class Meta:
        """Meta data of the table."""

        verbose_name = gettext_lazy("Import job")
        verbose_name_plural = gettext_lazy("Import jobs")

    def __str__(self) -> str:
        return f"Import #{self.id} by {self.user} ({self.get_status_display()})"


class UnmatchedEntry(AbstractBaseModel):
    """Row of an import file that was not matched with a movie of the catalog."""

    TITLE_MAX_LEN = 255
    REASON_NOT_FOUND = "not_found"
    REASON_AMBIGUOUS = "ambiguous"
    REASON_INVALID = "invalid_row"
    REASON_CHOICES = (
        (REASON_NOT_FOUND, gettext_lazy("Movie not found")),
        (REASON_AMBIGUOUS, gettext_lazy("Multiple movies matched")),
        (REASON_INVALID, gettext_lazy("Invalid CSV row")),
    )

    reason = CharField(
        max_length=30,
        choices=REASON_CHOICES,
        default=REASON_NOT_FOUND,
        verbose_name=gettext_lazy("Reason"),
    )
    watched_at = DateField(
        null=True, blank=True, verbose_name=gettext_lazy("Watched at")
    )
    review = TextField(blank=True, default="", verbose_name=gettext_lazy("Review"))

    job = ForeignKey(
        to=ImportJob,
        on_delete=CASCADE,
        related_name="unmatched_entries",
        verbose_name=gettext_lazy("Import job"),
    )
    title = CharField(
        max_length=TITLE_MAX_LEN,
        verbose_name=gettext_lazy("Title"),
    )
    year = PositiveIntegerField(
        null=True,
        blank=True,
        verbose_name=gettext_lazy("Year"),
    )
    raw_rating = FloatField(
        null=True,
        blank=True,
        verbose_name=gettext_lazy("Raw rating"),
    )
    resolved_movie = ForeignKey(
        to=Movie,
        on_delete=SET_NULL,
        null=True,
        blank=True,
        related_name="unmatched_entries",
        verbose_name=gettext_lazy("Resolved movie"),
    )

    class Meta:
        """Meta data of the table."""

        verbose_name = gettext_lazy("Unmatched entry")
        verbose_name_plural = gettext_lazy("Unmatched entries")

    def __str__(self) -> str:
        return f"{self.title} ({self.year})"


class TasteProfile(AbstractBaseModel):
    """How much a user likes a genre or a person: from -1 to 1."""

    MIN_WEIGHT = -1.0
    MAX_WEIGHT = 1.0

    user = ForeignKey(
        to=settings.AUTH_USER_MODEL,
        on_delete=CASCADE,
        related_name="taste_profiles",
        verbose_name=gettext_lazy("User"),
    )
    genre = ForeignKey(
        to=Genre,
        on_delete=PROTECT,
        null=True,
        blank=True,
        related_name="taste_profiles",
        verbose_name=gettext_lazy("Genre"),
    )
    person = ForeignKey(
        to=Person,
        on_delete=PROTECT,
        null=True,
        blank=True,
        related_name="taste_profiles",
        verbose_name=gettext_lazy("Person"),
    )
    weight = FloatField(
        default=0.0,
        validators=[
            MinValueValidator(MIN_WEIGHT),
            MaxValueValidator(MAX_WEIGHT),
        ],
        verbose_name=gettext_lazy("Weight"),
    )

    class Meta:
        """Meta data of the table."""

        verbose_name = gettext_lazy("Taste profile")
        verbose_name_plural = gettext_lazy("Taste profiles")
        constraints: ClassVar = [
            UniqueConstraint(
                fields=("user", "genre"),
                condition=Q(genre__isnull=False),
                name="unique_taste_user_genre",
            ),
            UniqueConstraint(
                fields=("user", "person"),
                condition=Q(person__isnull=False),
                name="unique_taste_user_person",
            ),
            CheckConstraint(
                condition=Q(genre__isnull=False, person__isnull=True)
                | Q(genre__isnull=True, person__isnull=False),
                name="taste_exactly_one_target",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.user} - {self.genre or self.person}: {self.weight}"


class WatchlistItem(AbstractBaseModel):
    """Movie that a user wants to watch."""

    user = ForeignKey(
        to=settings.AUTH_USER_MODEL,
        on_delete=CASCADE,
        related_name="watchlist",
        verbose_name=gettext_lazy("User"),
    )
    movie = ForeignKey(
        to=Movie,
        on_delete=PROTECT,
        related_name="watchlist_items",
        verbose_name=gettext_lazy("Movie"),
    )
    is_watched = BooleanField(
        default=False,
        verbose_name=gettext_lazy("Is watched"),
    )

    class Meta:
        """Meta data of the table."""

        verbose_name = gettext_lazy("Watchlist item")
        verbose_name_plural = gettext_lazy("Watchlist items")
        constraints: ClassVar = [
            UniqueConstraint(
                fields=("user", "movie"),
                name="unique_user_movie_watchlist",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.user} wants to watch {self.movie}"
