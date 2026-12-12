from django.contrib.admin.views.decorators import staff_member_required
from django.core.exceptions import ObjectDoesNotExist
from django.core.paginator import Paginator
from django.db.models import Count, Q
from django.http import HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404, render
from django.utils.translation import gettext_lazy

from apps.core.utils import is_valid_id
from apps.movies.models import Genre, Movie, MovieCredit
from apps.rooms.models import Room
from apps.voting.models import Vote

HOME_MOVIES_LIMIT = 12
HOME_ROOMS_LIMIT = 4
MOVIES_PER_PAGE = 24
CAST_LIMIT = 12

SORTS = {
    "popular": ("-popularity", gettext_lazy("Popular")),
    "rating": ("-tmdb_rating", gettext_lazy("The best of ratings")),
    "new": ("-year", gettext_lazy("New")),
    "title": ("title", gettext_lazy("Titles")),
}

ROOM_STATUSES = [
    (Room.STATUS_OPEN, gettext_lazy("Open")),
    (Room.STATUS_VOTING, gettext_lazy("Voting")),
    (Room.STATUS_FINISHED, gettext_lazy("Finished")),
]


def home(request: HttpRequest) -> HttpResponse:
    """Landing page: popular movies, counters and rooms voting tonight."""
    movies = Movie.objects.order_by("-popularity")[:HOME_MOVIES_LIMIT]
    stats = {
        "movies": Movie.objects.count(),
        "genres": Genre.objects.count(),
        "rooms": Room.objects.count(),
        "votes": Vote.objects.count(),
    }
    tonight = []
    if request.user.is_staff:
        tonight = (
            Room.objects.filter(status=Room.STATUS_VOTING)
            .select_related("owner")
            .annotate(member_count=Count("members", distinct=True))
            .order_by("-created_at")[:HOME_ROOMS_LIMIT]
        )
    return render(
        request, "web/home.html", {"movies": movies, "stats": stats, "tonight": tonight}
    )


def movie_list(request: HttpRequest) -> HttpResponse:
    """Catalog page with search, genre filter, sorting and pages."""
    qs = Movie.objects.prefetch_related("genres")
    q = request.GET.get("q", "").strip()
    genre = request.GET.get("genre", "")
    sort = request.GET.get("sort", "popular")
    if sort not in SORTS:
        sort = "popular"
    if q:
        qs = qs.filter(Q(title__icontains=q) | Q(original_title__icontains=q))
    if is_valid_id(genre):
        qs = qs.filter(genres__id=int(genre))
    qs = qs.order_by(SORTS[sort][0], "id")
    page = Paginator(qs, MOVIES_PER_PAGE).get_page(request.GET.get("page"))
    params = request.GET.copy()
    params.pop("page", None)
    return render(
        request,
        "web/movies.html",
        {
            "page": page,
            "q": q,
            "genre": genre,
            "sort": sort,
            "genres": Genre.objects.order_by("name"),
            "sorts": [(k, v[1]) for k, v in SORTS.items()],
            "querystring": params.urlencode(),
        },
    )


def movie_detail(request: HttpRequest, pk: int) -> HttpResponse:
    """Movie page with directors and cast."""
    movie = get_object_or_404(Movie.objects.prefetch_related("genres"), pk=pk)
    credits = (
        MovieCredit.objects.filter(movie=movie)
        .select_related("person")
        .order_by("order", "id")
    )
    return render(
        request,
        "web/movie_detail.html",
        {
            "movie": movie,
            "directors": [c.person for c in credits if c.role == "director"],
            "cast": [c.person for c in credits if c.role == "actor"][:CAST_LIMIT],
        },
    )


@staff_member_required
def room_list(request: HttpRequest) -> HttpResponse:
    """Staff page: rooms with an optional status filter."""
    status = request.GET.get("status", "")
    qs = (
        Room.objects.select_related("owner")
        .annotate(member_count=Count("members", distinct=True))
        .order_by("-created_at")
    )
    if status in dict(ROOM_STATUSES):
        qs = qs.filter(status=status)
    return render(
        request,
        "web/rooms.html",
        {
            "rooms": qs,
            "status": status,
            "statuses": ROOM_STATUSES,
        },
    )


@staff_member_required
def room_detail(request: HttpRequest, code: str) -> HttpResponse:
    """Staff page: members and voting rounds of a room."""
    room = get_object_or_404(Room.objects.select_related("owner"), code=code)
    members = room.members.select_related("user").order_by("created_at")
    rounds = []
    for session in room.voting_sessions.order_by("round_number"):
        candidates = list(
            session.candidates.select_related("movie")
            .annotate(
                likes=Count("votes", filter=Q(votes__value="like"), distinct=True),
                dislikes=Count(
                    "votes", filter=Q(votes__value="dislike"), distinct=True
                ),
            )
            .order_by("-group_score", "id")
        )
        try:
            result = session.result
        except ObjectDoesNotExist:
            result = None
        rounds.append(
            {
                "session": session,
                "candidates": candidates,
                "result": result,
                "voters": max([c.likes + c.dislikes for c in candidates] or [0]),
            }
        )
    return render(
        request,
        "web/room_detail.html",
        {
            "room": room,
            "members": members,
            "rounds": rounds,
            "ready_count": sum(1 for m in members if m.is_ready),
        },
    )
