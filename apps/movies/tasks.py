from typing import Any

from celery import shared_task

from apps.movies.caches import (
    GenreListCacheAccessor,
    MovieDetailCacheAccessor,
    PopularMoviesCacheAccessor,
)
from apps.movies.models import Genre, Movie, MovieCredit, Person
from apps.movies.tmdb import TMDBClient, TMDBError

CAST_LIMIT = 5
POPULAR_PAGES = 2
DIRECTOR_JOB = "Director"


def get_year(release_date: str) -> int:
    """Take the year from a date like '2010-07-15'. 0 if the date is empty."""
    return int(release_date[:4]) if release_date else 0


def save_genres(movie: Movie, data: dict[str, dict[str, Any]]) -> None:
    """Create or update the genres of the movie in three languages."""
    names_ru: dict[int, str] = {
        genre["id"]: genre["name"] for genre in data["ru"].get("genres", [])
    }
    names_kk: dict[int, str] = {
        genre["id"]: genre["name"] for genre in data["kk"].get("genres", [])
    }
    genres: list[Genre] = []
    for genre_data in data["en"].get("genres", []):
        genre, _ = Genre.objects.update_or_create(
            tmdb_id=genre_data["id"],
            defaults={
                "name": genre_data["name"],
                "name_ru": names_ru.get(genre_data["id"], ""),
                "name_kk": names_kk.get(genre_data["id"], ""),
            },
        )
        genres.append(genre)
    movie.genres.set(genres)


def save_credits(movie: Movie, credits: dict[str, Any]) -> None:
    """Create or update the director and the main actors of the movie."""
    people: list[tuple[dict[str, Any], str, int]] = [
        (member, Person.ROLE_DIRECTOR, 0)
        for member in credits.get("crew", [])
        if member.get("job") == DIRECTOR_JOB
    ]
    people += [
        (member, Person.ROLE_ACTOR, member.get("order", 0))
        for member in credits.get("cast", [])[:CAST_LIMIT]
    ]
    for member, role, order in people:
        person, _ = Person.objects.update_or_create(
            tmdb_id=member["id"],
            defaults={"name": member["name"], "known_for": role},
        )
        MovieCredit.objects.update_or_create(
            movie=movie,
            person=person,
            role=role,
            defaults={"order": order},
        )


@shared_task(autoretry_for=(TMDBError,), retry_backoff=True, max_retries=3)
def import_movie_from_tmdb(tmdb_id: int) -> int:
    """On demand: load one movie from TMDB in three languages and save it."""
    client = TMDBClient()
    data: dict[str, dict[str, Any]] = {
        language: client.get_movie(tmdb_id=tmdb_id, language=language)
        for language in TMDBClient.LANGUAGE_CODES
    }
    english: dict[str, Any] = data["en"]
    movie, _ = Movie.objects.update_or_create(
        tmdb_id=tmdb_id,
        defaults={
            "title": english.get("title", ""),
            "title_ru": data["ru"].get("title", ""),
            "title_kk": data["kk"].get("title", ""),
            "original_title": english.get("original_title", ""),
            "year": get_year(english.get("release_date", "")),
            "runtime": english.get("runtime"),
            "overview": english.get("overview", ""),
            "overview_ru": data["ru"].get("overview", ""),
            "overview_kk": data["kk"].get("overview", ""),
            "poster_path": english.get("poster_path") or "",
            "tmdb_rating": english.get("vote_average", 0.0),
            "popularity": english.get("popularity", 0.0),
        },
    )
    save_genres(movie, data)
    save_credits(movie, english.get("credits", {}))
    MovieDetailCacheAccessor.delete(movie.id)
    GenreListCacheAccessor.delete()
    PopularMoviesCacheAccessor.delete()
    return movie.id


@shared_task(autoretry_for=(TMDBError,), retry_backoff=True, max_retries=3)
def sync_popular_movies() -> int:
    """Periodic: update ratings of known movies and import new popular ones."""
    client = TMDBClient()
    new_movies_count = 0
    for page in range(1, POPULAR_PAGES + 1):
        for item in client.get_popular(page=page).get("results", []):
            updated_count: int = Movie.objects.filter(tmdb_id=item["id"]).update(
                tmdb_rating=item.get("vote_average", 0.0),
                popularity=item.get("popularity", 0.0),
            )
            if not updated_count:
                import_movie_from_tmdb.delay(item["id"])
                new_movies_count += 1
    PopularMoviesCacheAccessor.delete()
    return new_movies_count
