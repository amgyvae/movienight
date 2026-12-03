from rest_framework.serializers import (
    CharField,
    IntegerField,
    ModelSerializer,
    Serializer,
)

from apps.movies.models import Genre, Movie, MovieCredit, Person


# ----------------------------------------------
# Genre
#
class GenreBaseSerializer(ModelSerializer):
    """Base serializer for Genre model."""

    class Meta:
        """Meta data of the Serializer."""

        model = Genre
        fields = "__all__"


class GenreListSerializer(GenreBaseSerializer):
    """Serializer for listing Genre instances."""

    class Meta(GenreBaseSerializer.Meta):
        """Meta data of the Serializer."""

        fields = (
            "id",
            "name",
            "name_ru",
            "name_kk",
        )


class GenreDetailSerializer(GenreBaseSerializer):
    """Serializer for displaying one Genre instance."""

    class Meta(GenreBaseSerializer.Meta):
        """Meta data of the Serializer."""

        fields = (
            "id",
            "tmdb_id",
            "name",
            "name_ru",
            "name_kk",
            "created_at",
            "updated_at",
        )


class GenreCreateSerializer(GenreBaseSerializer):
    """Serializer for creating Genre instances."""

    class Meta(GenreBaseSerializer.Meta):
        """Meta data of the Serializer."""

        fields = (
            "tmdb_id",
            "name",
            "name_ru",
            "name_kk",
        )


class GenreUpdateSerializer(GenreBaseSerializer):
    """Serializer for updating Genre instances."""

    class Meta(GenreBaseSerializer.Meta):
        """Meta data of the Serializer."""

        fields = (
            "name",
            "name_ru",
            "name_kk",
        )


# ----------------------------------------------
# Person
#
class PersonBaseSerializer(ModelSerializer):
    """Base serializer for Person model."""

    class Meta:
        """Meta data of the Serializer."""

        model = Person
        fields = "__all__"


class PersonListSerializer(PersonBaseSerializer):
    """Serializer for listing Person instances."""

    class Meta(PersonBaseSerializer.Meta):
        """Meta data of the Serializer."""

        fields = (
            "id",
            "name",
            "known_for",
        )


class PersonDetailSerializer(PersonBaseSerializer):
    """Serializer for displaying one Person instance."""

    class Meta(PersonBaseSerializer.Meta):
        """Meta data of the Serializer."""

        fields = (
            "id",
            "tmdb_id",
            "name",
            "known_for",
            "created_at",
            "updated_at",
        )


class PersonCreateSerializer(PersonBaseSerializer):
    """Serializer for creating Person instances."""

    class Meta(PersonBaseSerializer.Meta):
        """Meta data of the Serializer."""

        fields = (
            "tmdb_id",
            "name",
            "known_for",
        )


class PersonUpdateSerializer(PersonBaseSerializer):
    """Serializer for updating Person instances."""

    class Meta(PersonBaseSerializer.Meta):
        """Meta data of the Serializer."""

        fields = (
            "name",
            "known_for",
        )


# ----------------------------------------------
# MovieCredit
#
class MovieCreditBaseSerializer(ModelSerializer):
    """Base serializer for MovieCredit model."""

    class Meta:
        """Meta data of the Serializer."""

        model = MovieCredit
        fields = "__all__"


class MovieCreditListSerializer(MovieCreditBaseSerializer):
    """Serializer for listing the credits of a movie."""

    person_name = CharField(
        source="person.name",
        read_only=True,
    )

    class Meta(MovieCreditBaseSerializer.Meta):
        """Meta data of the Serializer."""

        fields = (
            "id",
            "person",
            "person_name",
            "role",
            "order",
        )


class MovieCreditCreateSerializer(MovieCreditBaseSerializer):
    """Serializer for creating MovieCredit instances."""

    class Meta(MovieCreditBaseSerializer.Meta):
        """Meta data of the Serializer."""

        fields = (
            "movie",
            "person",
            "role",
            "order",
        )


class MovieCreditUpdateSerializer(MovieCreditBaseSerializer):
    """Serializer for updating MovieCredit instances."""

    class Meta(MovieCreditBaseSerializer.Meta):
        """Meta data of the Serializer."""

        fields = (
            "role",
            "order",
        )


# ----------------------------------------------
# Movie
#
class MovieBaseSerializer(ModelSerializer):
    """Base serializer for Movie model."""

    class Meta:
        """Meta data of the Serializer."""

        model = Movie
        fields = "__all__"


class MovieListSerializer(MovieBaseSerializer):
    """Serializer for listing Movie instances."""

    genres = GenreListSerializer(
        many=True,
        read_only=True,
    )

    class Meta(MovieBaseSerializer.Meta):
        """Meta data of the Serializer."""

        fields = (
            "id",
            "title",
            "title_ru",
            "title_kk",
            "year",
            "full_poster_url",
            "tmdb_rating",
            "genres",
        )


class MovieDetailSerializer(MovieBaseSerializer):
    """Serializer for displaying one Movie instance."""

    genres = GenreListSerializer(
        many=True,
        read_only=True,
    )
    credits = MovieCreditListSerializer(
        many=True,
        read_only=True,
    )

    class Meta(MovieBaseSerializer.Meta):
        """Meta data of the Serializer."""

        fields = (
            "id",
            "tmdb_id",
            "title",
            "title_ru",
            "title_kk",
            "original_title",
            "year",
            "runtime",
            "overview",
            "overview_ru",
            "overview_kk",
            "full_poster_url",
            "tmdb_rating",
            "popularity",
            "genres",
            "credits",
            "created_at",
            "updated_at",
        )


class MovieCreateSerializer(MovieBaseSerializer):
    """Serializer for creating Movie instances."""

    class Meta(MovieBaseSerializer.Meta):
        """Meta data of the Serializer."""

        fields = (
            "tmdb_id",
            "title",
            "title_ru",
            "title_kk",
            "original_title",
            "year",
            "runtime",
            "overview",
            "overview_ru",
            "overview_kk",
            "poster_path",
            "tmdb_rating",
            "popularity",
            "genres",
        )


class MovieUpdateSerializer(MovieBaseSerializer):
    """Serializer for updating Movie instances."""

    class Meta(MovieBaseSerializer.Meta):
        """Meta data of the Serializer."""

        fields = (
            "title",
            "title_ru",
            "title_kk",
            "original_title",
            "year",
            "runtime",
            "overview",
            "overview_ru",
            "overview_kk",
            "poster_path",
            "tmdb_rating",
            "popularity",
            "genres",
        )


class MovieImportSerializer(Serializer):
    """Serializer for the TMDB import request."""

    MIN_TMDB_ID = 1

    tmdb_id = IntegerField(
        min_value=MIN_TMDB_ID,
    )

    class Meta:
        """Meta data of the Serializer."""

        fields = ("tmdb_id",)
        