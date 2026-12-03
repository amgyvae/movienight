from datetime import datetime

from django.utils import timezone
from django.utils.translation import get_language, gettext_lazy
from rest_framework.serializers import (
    CharField,
    IntegerField,
    ModelSerializer,
    SerializerMethodField,
    ValidationError,
)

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
    class Meta:
        model = Genre
        fields = ("id", "name", "name_ru", "name_kk")


class VotingMovieSerializer(ModelSerializer):
    title = SerializerMethodField()
    genres = VotingGenreSerializer(many=True, read_only=True)

    class Meta:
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


class VotingSessionCreateSerializer(VotingSessionBaseSerializer):
    """Serializer for one more round in a room that has finished."""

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


class VotingSessionUpdateSerializer(VotingSessionBaseSerializer):
    """Serializer for moving the deadline of a session."""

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


class CandidateCreateSerializer(CandidateBaseSerializer):
    """Serializer for adding a movie to the session by hand."""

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


class VoteCreateSerializer(VoteBaseSerializer):
    """Serializer for voting."""

    class Meta(VoteBaseSerializer.Meta):
        """Meta data of the Serializer."""

        fields = (
            "candidate",
            "value",
        )


class VoteUpdateSerializer(VoteBaseSerializer):
    """Serializer for changing like to dislike and back."""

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
