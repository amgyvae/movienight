from datetime import timedelta
from typing import Any

from django.core.files.base import ContentFile
from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from apps.movies.models import Genre, Movie, MovieCredit, Person
from apps.preferences.models import (
    ImportJob,
    UnmatchedEntry,
    UserRating,
    WatchlistItem,
)
from apps.preferences.tasks import recalculate_taste_profile
from apps.rooms.models import Room, RoomMember
from apps.users.models import Friendship, User
from apps.voting.models import Candidate, Result, Vote, VotingSession

DEMO_PASSWORD = "Movie12345!"
DEMO_ROOM_CODE = "DEMO26"
FINISHED_ROOM_CODE = "DONE26"

DEMO_USERS = (
    ("nuray@test.com", "nuray", "ru"),
    ("margulan@test.com", "margulan", "kk"),
    ("amina@test.com", "amina", "en"),
)

# (tmdb_id, name, name_ru, name_kk)
DEMO_GENRES = (
    (28, "Action", "Боевик", "Экшн"),
    (35, "Comedy", "Комедия", "Комедия"),
    (18, "Drama", "Драма", "Драма"),
    (878, "Science Fiction", "Фантастика", "Фантастика"),
)

# (tmdb_id, title, title_ru, year, rating, popularity, genre tmdb ids)
DEMO_MOVIES = (
    (27205, "Inception", "Начало", 2010, 8.4, 90.0, (28, 878)),
    (157336, "Interstellar", "Интерстеллар", 2014, 8.4, 95.0, (18, 878)),
    (155, "The Dark Knight", "Тёмный рыцарь", 2008, 8.5, 85.0, (28, 18)),
    (13, "Forrest Gump", "Форрест Гамп", 1994, 8.5, 70.0, (35, 18)),
    (603, "The Matrix", "Матрица", 1999, 8.2, 80.0, (28, 878)),
    (
        120467,
        "The Grand Budapest Hotel",
        "Отель «Гранд Будапешт»",
        2014,
        8.0,
        60.0,
        (35, 18),
    ),
    (438631, "Dune", "Дюна", 2021, 7.8, 88.0, (878, 18)),
    (546554, "Knives Out", "Достать ножи", 2019, 7.8, 65.0, (35,)),
    (680, "Pulp Fiction", "Криминальное чтиво", 1994, 8.5, 75.0, (28, 35)),
    (550, "Fight Club", "Бойцовский клуб", 1999, 8.4, 72.0, (18,)),
    (329865, "Arrival", "Прибытие", 2016, 7.6, 55.0, (878, 18)),
    (77338, "The Intouchables", "1+1", 2011, 8.3, 58.0, (35, 18)),
    (335984, "Blade Runner 2049", "Бегущий по лезвию 2049", 2017, 7.5, 62.0, (878,)),
    (98, "Gladiator", "Гладиатор", 2000, 8.2, 68.0, (28, 18)),
)

# (tmdb_id, name, role, movie tmdb ids)
DEMO_PEOPLE = (
    (525, "Christopher Nolan", Person.ROLE_DIRECTOR, (27205, 157336, 155)),
    (6193, "Leonardo DiCaprio", Person.ROLE_ACTOR, (27205,)),
    (10297, "Matthew McConaughey", Person.ROLE_ACTOR, (157336,)),
    (3894, "Christian Bale", Person.ROLE_ACTOR, (155,)),
    (6384, "Keanu Reeves", Person.ROLE_ACTOR, (603,)),
    (1, "Denis Villeneuve", Person.ROLE_DIRECTOR, (438631, 329865)),
)

# Movies of the watchlist of each user: (tmdb_id, is_watched)
DEMO_WATCHLIST = {
    "nuray": ((603, False), (438631, False), (27205, True)),
    "margulan": ((680, False), (550, True)),
    "amina": ((329865, False),),
}

DEMO_IMPORT_CSV = (
    "Date,Name,Year,Letterboxd URI,Rating\n"
    "2026-01-02,Inception,2010,https://boxd.it/1,4.5\n"
    "2026-01-03,Unknown Film,2020,https://boxd.it/2,3.0\n"
)
FINISHED_ROUND_VOTES = (
    # (movie tmdb id, group score, {username: value})
    (603, 0.9, {"nuray": Vote.VALUE_LIKE, "margulan": Vote.VALUE_LIKE}),
    (438631, 0.7, {"nuray": Vote.VALUE_LIKE, "amina": Vote.VALUE_DISLIKE}),
    (680, 0.4, {"margulan": Vote.VALUE_DISLIKE, "amina": Vote.VALUE_DISLIKE}),
)

# Every user rated some movies (0-10), the rest are left for the voting.
DEMO_RATINGS = {
    "nuray": {27205: 9.0, 13: 6.0},
    "margulan": {155: 9.0, 120467: 4.0},
    "amina": {157336: 8.0, 546554: 7.0},
}


class Command(BaseCommand):
    """python manage.py seed_demo -- demo data for Postman and the defense."""

    help = "Fill every model: users, movies, people, ratings, rooms and voting."

    @transaction.atomic
    def handle(self, *args: Any, **options: Any) -> None:
        """Create all demo data; safe to run again."""
        users: dict[str, User] = self.create_users()
        self.create_friendships(users)
        movies: dict[int, Movie] = self.create_movies()
        self.create_ratings(users, movies)
        self.create_room(users)
        self.create_people_and_credits(movies)
        self.create_watchlist(users, movies)
        self.create_import_job(users)
        self.create_finished_voting(users, movies)
        self.create_taste_profiles(users)
        self.stdout.write(
            self.style.SUCCESS(
                f"Demo data is ready. Room code: {DEMO_ROOM_CODE}, "
                f"password of every user: {DEMO_PASSWORD}"
            )
        )

    def create_taste_profiles(self, users: dict[str, User]) -> None:
        """Calculate taste profiles synchronously, without Celery."""
        for user in users.values():
            recalculate_taste_profile(user.id)

    def create_people_and_credits(self, movies: dict[int, Movie]) -> None:
        """Actors and directors with their credits in the movies."""
        for tmdb_id, name, role, movie_ids in DEMO_PEOPLE:
            person, _ = Person.objects.get_or_create(
                tmdb_id=tmdb_id,
                defaults={"name": name, "known_for": role},
            )
            for order, movie_id in enumerate(movie_ids):
                MovieCredit.objects.get_or_create(
                    movie=movies[movie_id],
                    person=person,
                    role=role,
                    defaults={"order": order},
                )

    def create_watchlist(
        self, users: dict[str, User], movies: dict[int, Movie]
    ) -> None:
        """Movies that every user wants to watch."""
        for username, items in DEMO_WATCHLIST.items():
            for tmdb_id, is_watched in items:
                WatchlistItem.objects.update_or_create(
                    user=users[username],
                    movie=movies[tmdb_id],
                    defaults={"is_watched": is_watched},
                )

    def create_import_job(self, users: dict[str, User]) -> None:
        """Completed Letterboxd import with one row that was not matched."""
        user = users["nuray"]
        if ImportJob.objects.filter(user=user).exists():
            return
        job = ImportJob(
            user=user,
            source=UserRating.SOURCE_LETTERBOXD,
            status=ImportJob.STATUS_COMPLETED,
            total=2,
            matched=1,
            failed=1,
        )
        job.file.save("demo_letterboxd.csv", ContentFile(DEMO_IMPORT_CSV), save=True)
        UnmatchedEntry.objects.create(
            job=job,
            title="Unknown Film",
            year=2020,
            raw_rating=3.0,
            reason=UnmatchedEntry.REASON_NOT_FOUND,
        )

    def create_finished_voting(
        self, users: dict[str, User], movies: dict[int, Movie]
    ) -> None:
        """Finished room: one voting round with candidates, votes and result."""
        room, created = Room.objects.get_or_create(
            code=FINISHED_ROOM_CODE,
            defaults={
                "name": "Last Saturday",
                "owner": users["nuray"],
                "status": Room.STATUS_FINISHED,
            },
        )
        if not created:
            return
        for user in users.values():
            RoomMember.objects.get_or_create(room=room, user=user, is_ready=True)
        now = timezone.now()
        session = VotingSession.objects.create(
            room=room,
            round_number=1,
            status=VotingSession.STATUS_FINISHED,
            expires_at=now - timedelta(hours=1),
            finished_at=now - timedelta(hours=1),
        )
        winner: Movie | None = None
        winner_likes = -1
        for position, (tmdb_id, score, votes) in enumerate(FINISHED_ROUND_VOTES):
            candidate = Candidate.objects.create(
                session=session,
                movie=movies[tmdb_id],
                group_score=score,
                position=position,
            )
            for username, value in votes.items():
                Vote.objects.create(
                    candidate=candidate, user=users[username], value=value
                )
            likes = list(votes.values()).count(Vote.VALUE_LIKE)
            if likes > winner_likes:
                winner, winner_likes = movies[tmdb_id], likes
        Result.objects.create(session=session, movie=winner, likes_count=winner_likes)

    def create_users(self) -> dict[str, User]:
        """Three verified users with different languages."""
        users: dict[str, User] = {}
        for email, username, language in DEMO_USERS:
            user = User.objects.filter(email=email).first()
            if user is None:
                user = User.objects.create_user(
                    email=email,
                    username=username,
                    password=DEMO_PASSWORD,
                    preferred_language=language,
                    is_email_verified=True,
                )
            users[username] = user
        return users

    def create_friendships(self, users: dict[str, User]) -> None:
        """nuray is a friend of margulan and amina."""
        for friend in ("margulan", "amina"):
            Friendship.objects.get_or_create(
                from_user=users["nuray"],
                to_user=users[friend],
                defaults={"status": Friendship.STATUS_ACCEPTED},
            )

    def create_movies(self) -> dict[int, Movie]:
        """Genres in three languages and movies with genres."""
        genres: dict[int, Genre] = {}
        for tmdb_id, name, name_ru, name_kk in DEMO_GENRES:
            genres[tmdb_id], _ = Genre.objects.get_or_create(
                tmdb_id=tmdb_id,
                defaults={"name": name, "name_ru": name_ru, "name_kk": name_kk},
            )
        movies: dict[int, Movie] = {}
        for (
            tmdb_id,
            title,
            title_ru,
            year,
            rating,
            popularity,
            genre_ids,
        ) in DEMO_MOVIES:
            movie, _ = Movie.objects.get_or_create(
                tmdb_id=tmdb_id,
                defaults={
                    "title": title,
                    "title_ru": title_ru,
                    "original_title": title,
                    "year": year,
                    "tmdb_rating": rating,
                    "popularity": popularity,
                },
            )
            movie.genres.set([genres[genre_id] for genre_id in genre_ids])
            movies[tmdb_id] = movie
        return movies

    def create_ratings(self, users: dict[str, User], movies: dict[int, Movie]) -> None:
        """Manual ratings, so every user has a taste profile."""
        for username, ratings in DEMO_RATINGS.items():
            for tmdb_id, rating in ratings.items():
                UserRating.objects.update_or_create(
                    user=users[username],
                    movie=movies[tmdb_id],
                    defaults={
                        "raw_rating": rating,
                        "normalized_rating": rating,
                        "source": UserRating.SOURCE_MANUAL,
                    },
                )

    def create_room(self, users: dict[str, User]) -> None:
        """Open room of nuray with all three users."""
        room, _ = Room.objects.get_or_create(
            code=DEMO_ROOM_CODE,
            defaults={"name": "Friday movie night", "owner": users["nuray"]},
        )
        for user in users.values():
            RoomMember.objects.get_or_create(room=room, user=user)
