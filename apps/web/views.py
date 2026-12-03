from django.contrib.admin.views.decorators import staff_member_required
from django.core.exceptions import ObjectDoesNotExist
from django.core.paginator import Paginator
from django.db.models import Count, Q
from django.shortcuts import get_object_or_404, render

from apps.movies.models import Genre, Movie, MovieCredit
from apps.rooms.models import Room
from apps.voting.models import Vote

SORTS = {
    "popular": ("-popularity", "Popular"),
    "rating": ("-tmdb_rating", "The best of ratings"),
    "new": ("-year", "New"),
    "title": ("title", "Titles"),
}

ROOM_STATUSES = [("open", "Open"), ("voting", "Voting"), ("finished", "Finished")]


def home(request):
    movies = Movie.objects.order_by("-popularity")[:12]
    stats = {
        "movies": Movie.objects.count(),
        "genres": Genre.objects.count(),
        "rooms": Room.objects.count(),
        "votes": Vote.objects.count(),
    }
    tonight = []
    if request.user.is_staff:
        tonight = (
            Room.objects.filter(status="voting")
            .select_related("owner")
            .annotate(member_count=Count("members", distinct=True))
            .order_by("-created_at")[:4]
        )
    return render(
        request, "web/home.html", {"movies": movies, "stats": stats, "tonight": tonight}
    )


def movie_list(request):
    qs = Movie.objects.prefetch_related("genres")
    q = request.GET.get("q", "").strip()
    genre = request.GET.get("genre", "")
    sort = request.GET.get("sort", "popular")
    if sort not in SORTS:
        sort = "popular"
    if q:
        qs = qs.filter(Q(title__icontains=q) | Q(original_title__icontains=q))
    if genre.isdigit():
        qs = qs.filter(genres__id=int(genre))
    qs = qs.order_by(SORTS[sort][0], "id")
    page = Paginator(qs, 24).get_page(request.GET.get("page"))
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


def movie_detail(request, pk):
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
            "cast": [c.person for c in credits if c.role == "actor"][:12],
        },
    )


@staff_member_required
def room_list(request):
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
def room_detail(request, code):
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
