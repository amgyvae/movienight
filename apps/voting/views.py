from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils.translation import get_language, gettext
from django.views.decorators.http import require_POST

from apps.voting.models import Candidate, Result, VotingSession
from apps.voting.services.voting import (
    cast_vote,
    get_next_candidate,
)


def get_user_session(session_id, user):
    session = get_object_or_404(VotingSession, pk=session_id)

    if not session.room.members.filter(user=user).exists():
        raise PermissionDenied

    return session


@login_required
def swipe_view(request, session_id):
    session = get_user_session(session_id, request.user)

    if session.status == "completed":
        return redirect("voting:result", session_id=session.id)

    candidate = get_next_candidate(session, request.user)
    if candidate is not None:
        language = (get_language() or "en").split("-")[0]
        candidate.movie_title = (
            getattr(candidate.movie, f"title_{language}", "")
            if language in ("ru", "kk")
            else ""
        ) or candidate.movie.title

    return render(
        request,
        "voting/swipe.html",
        {
            "session": session,
            "candidate": candidate,
        },
    )


@login_required
@require_POST
def vote_view(request, session_id):
    session = get_user_session(session_id, request.user)

    candidate_id = request.POST.get("candidate_id")
    value = request.POST.get("value")

    try:
        cast_vote(session, candidate_id, request.user, value)
    except (ValueError, ValidationError, Candidate.DoesNotExist) as error:
        message = (
            error.messages[0] if isinstance(error, ValidationError) else str(error)
        )
        return JsonResponse({"error": message}, status=400)

    session.refresh_from_db()

    if session.status == "completed":
        result_exists = Result.objects.filter(session=session).exists()

        return JsonResponse(
            {
                "status": "completed",
                "result_url": reverse("voting:result", args=[session.id]),
                "has_winner": result_exists,
            }
        )

    candidate = get_next_candidate(session, request.user)

    if candidate is None:
        return JsonResponse({"status": "waiting"})

    return JsonResponse(
        {
            "status": "next",
            "candidate_id": candidate.id,
            "movie_title": (
                getattr(
                    candidate.movie,
                    f"title_{(get_language() or 'en').split('-')[0]}",
                    "",
                )
                if (get_language() or "en").split("-")[0] in ("ru", "kk")
                else ""
            )
            or candidate.movie.title,
            "group_score": candidate.group_score,
        }
    )


@login_required
def result_view(request, session_id):
    session = get_user_session(session_id, request.user)

    if session.status != "completed":
        return redirect("voting:swipe", session_id=session.id)

    result = Result.objects.filter(session=session).select_related("movie").first()
    if result is None:
        next_session = (
            VotingSession.objects.filter(
                room_id=session.room_id,
                round_number__gt=session.round_number,
            )
            .order_by("round_number")
            .first()
        )
        if next_session is not None:
            return redirect("voting:swipe", session_id=next_session.id)

    return render(
        request,
        "voting/result.html",
        {
            "session": session,
            "result": result,
            "no_winner_message": (
                gettext("No winner was found after three voting rounds.")
                if session.round_number >= VotingSession.MAX_ROUNDS
                else gettext("No movie could be selected for this round.")
            ),
            "movie_title": (
                getattr(
                    result.movie, f"title_{(get_language() or 'en').split('-')[0]}", ""
                )
                if result and (get_language() or "en").split("-")[0] in ("ru", "kk")
                else ""
            )
            if result
            else "",
        },
    )
