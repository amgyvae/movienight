from django.core.validators import MaxValueValidator, MinValueValidator
from django.db.models import (
    CASCADE,
    CharField,
    FloatField,
    ForeignKey,
    Index,
    IntegerField,
    ManyToManyField,
    PositiveBigIntegerField,
    PositiveIntegerField,
    TextField,
    UniqueConstraint,
)
from django.utils.translation import gettext_lazy

from apps.core.models import AbstractBaseModel


class Genre(AbstractBaseModel):
    """Movie genre with names in three languages."""

    NAME_MAX_LEN = 100

    tmdb_id = IntegerField(
        unique=True,
        verbose_name=gettext_lazy("TMDB ID"),
    )
    name = CharField(
        max_length=NAME_MAX_LEN,
        verbose_name=gettext_lazy("Name"),
    )
    name_ru = CharField(
        max_length=NAME_MAX_LEN,
        blank=True,
        default="",
        verbose_name=gettext_lazy("Name (Russian)"),
    )
    name_kk = CharField(
        max_length=NAME_MAX_LEN,
        blank=True,
        default="",
        verbose_name=gettext_lazy("Name (Kazakh)"),
    )

    class Meta:
        """Meta data of the table."""

        verbose_name = gettext_lazy("Genre")
        verbose_name_plural = gettext_lazy("Genres")
        ordering = ("name",)

    def __str__(self) -> str:
        return self.name


class Person(AbstractBaseModel):
    """Actor or director."""

    NAME_MAX_LEN = 255
    ROLE_MAX_LEN = 20
    ROLE_ACTOR = "actor"
    ROLE_DIRECTOR = "director"
    ROLE_CHOICES = (
        (ROLE_ACTOR, gettext_lazy("Actor")),
        (ROLE_DIRECTOR, gettext_lazy("Director")),
    )

    tmdb_id = IntegerField(
        unique=True,
        verbose_name=gettext_lazy("TMDB ID"),
    )
    name = CharField(
        max_length=NAME_MAX_LEN,
        verbose_name=gettext_lazy("Name"),
    )
    known_for = CharField(
        max_length=ROLE_MAX_LEN,
        choices=ROLE_CHOICES,
        verbose_name=gettext_lazy("Known for"),
    )

    class Meta:
        """Meta data of the table."""

        verbose_name = gettext_lazy("Person")
        verbose_name_plural = gettext_lazy("People")
        ordering = ("name",)

    def __str__(self) -> str:
        return self.name


class Movie(AbstractBaseModel):
    """Movie from the catalog with title and overview in three languages."""

    TITLE_MAX_LEN = 255
    POSTER_PATH_MAX_LEN = 255
    MIN_RATING = 0.0
    MAX_RATING = 10.0
    POSTER_BASE_URL = "https://image.tmdb.org/t/p/w500/"

    tmdb_id = IntegerField(
        unique=True,
        verbose_name=gettext_lazy("TMDB ID"),
    )
    title = CharField(
        max_length=TITLE_MAX_LEN,
        verbose_name=gettext_lazy("Title"),
    )
    title_ru = CharField(
        max_length=TITLE_MAX_LEN,
        blank=True,
        default="",
        verbose_name=gettext_lazy("Title (Russian)"),
    )
    title_kk = CharField(
        max_length=TITLE_MAX_LEN,
        blank=True,
        default="",
        verbose_name=gettext_lazy("Title (Kazakh)"),
    )
    original_title = CharField(
        max_length=TITLE_MAX_LEN,
        verbose_name=gettext_lazy("Original title"),
    )
    year = PositiveBigIntegerField(
        verbose_name=gettext_lazy("Year"),
    )
    runtime = PositiveIntegerField(
        null=True,
        blank=True,
        verbose_name=gettext_lazy("Runtime (minutes)"),
    )
    overview = TextField(
        blank=True,
        default="",
        verbose_name=gettext_lazy("Overview"),
    )
    overview_ru = TextField(
        blank=True,
        default="",
        verbose_name=gettext_lazy("Overview (Russian)"),
    )
    overview_kk = TextField(
        blank=True,
        default="",
        verbose_name=gettext_lazy("Overview (Kazakh)"),
    )
    poster_path = CharField(
        max_length=POSTER_PATH_MAX_LEN,
        blank=True,
        default="",
        verbose_name=gettext_lazy("Poster path"),
    )
    tmdb_rating = FloatField(
        default=MIN_RATING,
        validators=[
            MinValueValidator(MIN_RATING),
            MaxValueValidator(MAX_RATING),
        ],
        verbose_name=gettext_lazy("TMDB rating"),
    )
    popularity = FloatField(
        default=0.0,
        verbose_name=gettext_lazy("Popularity"),
    )
    genres = ManyToManyField(
        to=Genre,
        blank=True,
        related_name="movies",
        verbose_name=gettext_lazy("Genres"),
    )
    people = ManyToManyField(
        to=Person,
        blank=True,
        through="MovieCredit",
        related_name="movies",
        verbose_name=gettext_lazy("People"),
    )

    class Meta:
        """Meta data of the table."""

        verbose_name = gettext_lazy("Movie")
        verbose_name_plural = gettext_lazy("Movies")
        ordering = ("-popularity",)
        indexes = [
            Index(fields=("year",), name="movie_year_idx"),
            Index(fields=("-popularity",), name="movie_popularity_idx"),
        ]

    def __str__(self) -> str:
        return f"{self.title} ({self.year})"

    @property
    def full_poster_url(self) -> str:
        """Return the full poster URL or an empty string."""
        if not self.poster_path:
            return ""
        if self.poster_path.startswith(("https://", "http://")):
            return self.poster_path
        return f"{self.POSTER_BASE_URL}{self.poster_path.lstrip('/')}"


class MovieCredit(AbstractBaseModel):
    """Link between a movie and a person with a role."""

    movie = ForeignKey(
        to=Movie,
        on_delete=CASCADE,
        related_name="credits",
        verbose_name=gettext_lazy("Movie"),
    )
    person = ForeignKey(
        to=Person,
        on_delete=CASCADE,
        related_name="credits",
        verbose_name=gettext_lazy("Person"),
    )
    role = CharField(
        max_length=Person.ROLE_MAX_LEN,
        choices=Person.ROLE_CHOICES,
        verbose_name=gettext_lazy("Role"),
    )
    order = PositiveBigIntegerField(
        default=0,
        verbose_name=gettext_lazy("Order"),
    )

    class Meta:
        """Meta data of the table."""

        verbose_name = gettext_lazy("Movie credit")
        verbose_name_plural = gettext_lazy("Movie credits")
        ordering = ("movie_id", "role", "order")
        constraints = [
            UniqueConstraint(
                fields=("movie", "person", "role"),
                name="unique_movie_person_role",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.movie} - {self.person} ({self.get_role_display()})"
