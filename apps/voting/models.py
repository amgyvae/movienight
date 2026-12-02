from django.conf import settings
from django.db import models
from django.utils.translation import gettext_lazy as _


class VotingSession(models.Model):
    class Status(models.TextChoices):
        PREPARING = "preparing", _("Preparing")
        ACTIVE = "in_progress", _("In progress")
        FINISHED = "completed", _("Completed")

    room = models.ForeignKey(
        "rooms.Room",
        on_delete=models.CASCADE,
        related_name="voting_sessions",
    )

    round_number = models.PositiveIntegerField(default=1)

    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.PREPARING,
    )

    started_at = models.DateTimeField(auto_now_add=True)

    finished_at = models.DateTimeField(null=True, blank=True)

    expires_at = models.DateTimeField(null=True, blank=True)

    def __str__(self) -> str:
        return f"{self.room} round {self.round_number}"


class Candidate(models.Model):
    session = models.ForeignKey(
        VotingSession,
        on_delete=models.CASCADE,
        related_name="candidates",
    )

    movie = models.ForeignKey(
        "movies.Movie",
        on_delete=models.CASCADE,
    )

    group_score = models.FloatField()

    position = models.PositiveIntegerField()

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["session", "movie"],
                name="unique_session_candidate_movie",
            )
        ]

    def __str__(self) -> str:
        return f"{self.movie} ({self.group_score:.1f})"


class Vote(models.Model):
    class Value(models.TextChoices):
        LIKE = "like", _("Like")
        DISLIKE = "dislike", _("Dislike")

    candidate = models.ForeignKey(
        Candidate,
        on_delete=models.CASCADE,
        related_name="votes",
    )

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
    )

    value = models.CharField(max_length=10, choices=Value.choices)

    voted_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["candidate", "user"],
                name="unique_candidate_user_vote",
            )
        ]

    def __str__(self) -> str:
        return f"{self.user} {self.value} {self.candidate}"


class Result(models.Model):
    session = models.OneToOneField(
        VotingSession,
        on_delete=models.CASCADE,
        related_name="result",
    )

    movie = models.ForeignKey(
        "movies.Movie",
        on_delete=models.CASCADE,
    )

    likes_count = models.PositiveIntegerField()

    def __str__(self) -> str:
        return f"{self.movie}: {self.likes_count}"