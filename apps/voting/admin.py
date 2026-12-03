from django.contrib import admin

from apps.voting.models import Candidate, Result, Vote, VotingSession


class CandidateInline(admin.TabularInline):
    model = Candidate
    extra = 0
    readonly_fields = ("group_score",)


@admin.register(VotingSession)
class VotingSessionAdmin(admin.ModelAdmin):
    list_display = ("id", "room", "round_number", "status", "expires_at", "finished_at")
    list_filter = ("status",)
    list_select_related = ("room",)
    inlines = (CandidateInline,)


@admin.register(Candidate)
class CandidateAdmin(admin.ModelAdmin):
    list_display = ("id", "session", "movie", "group_score", "position")
    list_select_related = ("session", "movie")


@admin.register(Vote)
class VoteAdmin(admin.ModelAdmin):
    list_display = ("id", "user", "candidate", "value", "created_at")
    list_filter = ("value",)
    list_select_related = ("user", "candidate")


@admin.register(Result)
class ResultAdmin(admin.ModelAdmin):
    list_display = ("id", "session", "movie", "likes_count", "created_at")
    list_select_related = ("session", "movie")
