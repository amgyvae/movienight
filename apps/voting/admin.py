from django.contrib.admin import ModelAdmin, TabularInline, register

from apps.voting.models import Candidate, Result, Vote, VotingSession


class CandidateInline(TabularInline):
    """Candidates shown inside the session page."""

    model = Candidate
    extra = 0
    fields = (
        "position",
        "movie",
        "group_score",
    )
    readonly_fields = ("group_score",)


@register(VotingSession)
class VotingSessionAdmin(ModelAdmin):
    """VotingSession model admin configuration class."""

    list_display = (
        "id",
        "room",
        "round_number",
        "status",
        "expires_at",
        "finished_at",
    )
    list_filter = ("status",)
    search_fields = ("room__name",)
    list_select_related = ("room",)
    inlines = (CandidateInline,)


@register(Candidate)
class CandidateAdmin(ModelAdmin):
    """Candidate model admin configuration class."""

    list_display = (
        "id",
        "session",
        "movie",
        "group_score",
        "position",
    )
    search_fields = ("movie__title",)
    list_select_related = (
        "session",
        "movie",
    )


@register(Vote)
class VoteAdmin(ModelAdmin):
    """Vote model admin configuration class."""

    list_display = (
        "id",
        "user",
        "candidate",
        "value",
        "created_at",
    )
    list_filter = ("value",)
    list_select_related = (
        "user",
        "candidate",
    )


@register(Result)
class ResultAdmin(ModelAdmin):
    """Result model admin configuration class."""

    list_display = (
        "id",
        "session",
        "movie",
        "likes_count",
        "created_at",
    )
    list_select_related = (
        "session",
        "movie",
    )
