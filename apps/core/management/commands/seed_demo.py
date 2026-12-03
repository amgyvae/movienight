from typing import Any

from django.core.management.base import BaseCommand
from django.db import transaction

from apps.movies.models import Genre, Movie
from apps.preferences.models import UserRating
from apps.rooms.models import Room, RoomMember
from apps.users.models import Friendship, User

DEMO_PASSWORD = "Movie12345!"
DEMO_ROOM_CODE = "DEMO26"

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

# Every user rated some movies (0-10), the rest are left for the voting.
DEMO_RATINGS = {
    "nuray": {27205: 9.0, 13: 6.0},
    "margulan": {155: 9.0, 120467: 4.0},
    "amina": {157336: 8.0, 546554: 7.0},
}


class Command(BaseCommand):
    """python manage.py seed_demo -- demo data for Postman and the defense."""

    help = "Create demo users, movies, ratings and a room."

    @transaction.atomic
    def handle(self, *args: Any, **options: Any) -> None:
        users: dict[str, User] = self.create_users()
        self.create_friendships(users)
        movies: dict[int, Movie] = self.create_movies()
        self.create_ratings(users, movies)
        self.create_room(users)
        self.create_taste_profiles(users)
        self.stdout.write(
            self.style.SUCCESS(
                f"Demo data is ready. Room code: {DEMO_ROOM_CODE}, "
                f"password of every user: {DEMO_PASSWORD}"
            )
        )

    def create_taste_profiles(self, users: dict[str, User]) -> None:
        """Calculate taste profiles once preferences/tasks.py exists (part D)."""
        try:
            from apps.preferences.tasks import recalculate_taste_profile
        except ImportError:
            self.stdout.write(
                "Taste profiles skipped: apps/preferences/tasks.py is not ready yet."
            )
            return
        for user in users.values():
            recalculate_taste_profile(user.id)  # synchronous call, no Celery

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
