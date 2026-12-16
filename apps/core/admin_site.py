from typing import Any

from django.contrib.admin import AdminSite
from django.db.models import Avg, Count, Q
from django.http import HttpRequest
from django.template.response import TemplateResponse

from apps.movies.models import Genre
from apps.preferences.models import ImportJob
from apps.rooms.models import Room
from apps.users.models import User

TOP_LIMIT = 5
GENRE_LIMIT = 8


def build_dashboard() -> dict[str, Any]:
    """Collect the numbers of the admin home page with a few queries."""
    users = User.objects.aggregate(
        total=Count("id"),
        verified=Count("id", filter=Q(is_email_verified=True)),
        active=Count("id", filter=Q(is_active=True)),
    )
    genres = list(
        Genre.objects.annotate(movies_total=Count("movies"))
        .filter(movies_total__gt=0)
        .order_by("-movies_total")[:GENRE_LIMIT]
    )
    top_count: int = genres[0].movies_total if genres else 1
    top_users = (
        User.objects.annotate(
            ratings_total=Count("ratings"), average=Avg("ratings__normalized_rating")
        )
        .filter(ratings_total__gt=0)
        .order_by("-ratings_total")[:TOP_LIMIT]
    )
    jobs = ImportJob.objects.select_related("user").order_by("-created_at")[:TOP_LIMIT]
    rooms = dict(
        Room.objects.values_list("status").annotate(total=Count("id")).order_by()
    )
    return {
        "users": users,
        "genres": [
            {
                "name": genre.name,
                "total": genre.movies_total,
                "percent": round(genre.movies_total * 100 / top_count),
            }
            for genre in genres
        ],
        "top_users": top_users,
        "jobs": [
            {
                "id": job.id,
                "user": job.user.username,
                "status": job.get_status_display(),
                "percent": round((job.matched + job.failed) * 100 / job.total)
                if job.total
                else 0,
            }
            for job in jobs
        ],
        "rooms": rooms,
    }


class DashboardAdminSite(AdminSite):
    """Admin site whose home page shows the project statistics."""

    index_template = "admin/dashboard_index.html"

    def index(
        self,
        request: HttpRequest,
        extra_context: dict[str, Any] | None = None,
    ) -> TemplateResponse:
        """Add the dashboard numbers to the home page."""
        context: dict[str, Any] = {**(extra_context or {}), **build_dashboard()}
        return super().index(request, context)
