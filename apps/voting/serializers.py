from datetime import datetime

from django.utils import timezone
from django.utils.translation import get_language, gettext_lazy
from rest_framework.fields import ReadOnlyField
from rest_framework.serializers import (
    CharField,
    IntegerField,
    ModelSerializer,
    SerializerMethodField,
    ValidationError,
)

from apps.core.filters import QueryFilterSerializer, id_filter
from apps.core.mixins import WriteResponseMixin
from apps.movies.models import Genre, Movie
from apps.rooms.models import Room
from apps.voting.models import (
    Candidate,
    Result,
    Vote,
    VotingSession,
    localized_movie_title,
)


class VotingGenreSerializer(ModelSerializer):
    """Genre of a candidate movie."""

    class Meta:
        """Meta data of the Serializer."""

        model = Genre
        fields = ("id", "name", "name_ru", "name_kk")


class VotingMovieSerializer(ModelSerializer):
    """Candidate movie with the title in the active language."""

    title = SerializerMethodField()
    genres = VotingGenreSerializer(many=True, read_only=True)

    class Meta:
        """Meta data of the Serializer."""

        model = Movie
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

    def get_title(self, movie: Movie) -> str:
        """Return the title in the active language."""
        return localized_movie_title(movie, get_language() or "en")


# ----------------------------------------------
# VotingSession
#
class VotingSessionBaseSerializer(ModelSerializer):
    """Base serializer for VotingSession model."""

    class Meta:
        """Meta data of the Serializer."""

        model = VotingSession
        fields = "__all__"


class VotingSessionListSerializer(VotingSessionBaseSerializer):
    """Serializer for listing sessions."""

    status_label = CharField(source="get_status_display", read_only=True)

    class Meta(VotingSessionBaseSerializer.Meta):
        """Meta data of the Serializer."""

        fields = (
            "id",
            "room",
            "round_number",
            "status",
            "status_label",
            "expires_at",
            "finished_at",
            "created_at",
            "updated_at",
        )


class VotingSessionCreateSerializer(WriteResponseMixin, VotingSessionBaseSerializer):
    """Serializer for one more round in a room that has finished."""

    response_fields = (
        "id",
        "round_number",
        "status",
        "expires_at",
        "finished_at",
        "created_at",
        "updated_at",
    )

    class Meta(VotingSessionBaseSerializer.Meta):
        """Meta data of the Serializer."""

        fields = ("room",)

    def validate_room(self, value: Room) -> Room:
        """Only the owner, only after the previous round is over."""
        if value.owner_id != self.context["request"].user.id:
            raise ValidationError(gettext_lazy("Only the owner can start a round."))
        if value.status != Room.STATUS_FINISHED:
            raise ValidationError(gettext_lazy("The previous round is not over."))
        return value


class VotingSessionUpdateSerializer(WriteResponseMixin, VotingSessionBaseSerializer):
    """Serializer for moving the deadline of a session."""

    response_fields = (
        "id",
        "room",
        "round_number",
        "status",
        "finished_at",
        "created_at",
        "updated_at",
    )

    class Meta(VotingSessionBaseSerializer.Meta):
        """Meta data of the Serializer."""

        fields = ("expires_at",)

    def validate_expires_at(self, value: datetime) -> datetime:
        """The new deadline must be in the future."""
        if value <= timezone.now():
            raise ValidationError(gettext_lazy("The deadline must be in the future."))
        return value


# ----------------------------------------------
# Candidate
#
class CandidateBaseSerializer(ModelSerializer):
    """Base serializer for Candidate model."""

    class Meta:
        """Meta data of the Serializer."""

        model = Candidate
        fields = "__all__"


class CandidateListSerializer(CandidateBaseSerializer):
    """Serializer for listing candidates with their movie."""

    movie = VotingMovieSerializer(read_only=True)

    class Meta(CandidateBaseSerializer.Meta):
        """Meta data of the Serializer."""

        fields = (
            "id",
            "session",
            "movie",
            "group_score",
            "position",
        )


class CandidateCreateSerializer(WriteResponseMixin, CandidateBaseSerializer):
    """Serializer for adding a movie to the session by hand."""

    response_fields = ("id", "group_score", "position", "created_at", "updated_at")

    class Meta(CandidateBaseSerializer.Meta):
        """Meta data of the Serializer."""

        fields = (
            "session",
            "movie",
        )
        validators = []


# ----------------------------------------------
# Vote
#
class VoteBaseSerializer(ModelSerializer):
    """Base serializer for Vote model."""

    class Meta:
        """Meta data of the Serializer."""

        model = Vote
        fields = "__all__"


class VoteListSerializer(VoteBaseSerializer):
    """Serializer for listing my votes."""

    class Meta(VoteBaseSerializer.Meta):
        """Meta data of the Serializer."""

        fields = (
            "id",
            "candidate",
            "value",
            "created_at",
        )


class VoteCreateSerializer(WriteResponseMixin, VoteBaseSerializer):
    """Serializer for voting."""

    response_fields = ("id", "user", "created_at", "updated_at")

    class Meta(VoteBaseSerializer.Meta):
        """Meta data of the Serializer."""

        fields = (
            "candidate",
            "value",
        )


class VoteUpdateSerializer(WriteResponseMixin, VoteBaseSerializer):
    """Serializer for changing like to dislike and back."""

    response_fields = ("id", "candidate", "user", "created_at", "updated_at")

    class Meta(VoteBaseSerializer.Meta):
        """Meta data of the Serializer."""

        fields = ("value",)


# ----------------------------------------------
# Result
#
class ResultBaseSerializer(ModelSerializer):
    """Base serializer for Result model."""

    class Meta:
        """Meta data of the Serializer."""

        model = Result
        fields = "__all__"


class ResultListSerializer(ResultBaseSerializer):
    """Serializer for the winner of a session."""

    movie = VotingMovieSerializer(read_only=True)
    room = IntegerField(source="session.room_id", read_only=True)

    class Meta(ResultBaseSerializer.Meta):
        """Meta data of the Serializer."""

        fields = (
            "id",
            "session",
            "room",
            "movie",
            "likes_count",
            "created_at",
        )


class CandidateDetailSerializer(CandidateListSerializer):
    """Serializer for one object (retrieve and the answer of create/update)."""

    class Meta(CandidateListSerializer.Meta):
        """Meta data of the Serializer."""

        fields = (*CandidateListSerializer.Meta.fields, "created_at", "updated_at")


class ResultDetailSerializer(ResultListSerializer):
    """Serializer for one object (retrieve and the answer of create/update)."""

    class Meta(ResultListSerializer.Meta):
        """Meta data of the Serializer."""

        fields = (*ResultListSerializer.Meta.fields, "updated_at")


class VoteDetailSerializer(VoteListSerializer):
    """Serializer for one object (retrieve and the answer of create/update)."""

    class Meta(VoteListSerializer.Meta):
        """Meta data of the Serializer."""

        fields = (*VoteListSerializer.Meta.fields, "user", "updated_at")


class VotingSessionDetailSerializer(VotingSessionListSerializer):
    """Serializer for one object (retrieve and the answer of create/update)."""

    room_name = ReadOnlyField(source="room.name")

    class Meta(VotingSessionListSerializer.Meta):
        """Meta data of the Serializer."""

        fields = (*VotingSessionListSerializer.Meta.fields, "room_name")


# ----------------------------------------------
# Filters of the GET requests
#
class VotingSessionFilterSerializer(QueryFilterSerializer):
    """Query parameters of the sessions list: ?room=<id>."""

    room = id_filter()


class CandidateFilterSerializer(QueryFilterSerializer):
    """Query parameters of the candidates list: ?session=<id>."""

    session = id_filter()


class VoteFilterSerializer(QueryFilterSerializer):
    """Query parameters of the votes list: ?session=<id>."""

    session = id_filter()
