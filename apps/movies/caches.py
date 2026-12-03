from typing import Any, Optional

from django.core.cache import cache


class GenreListCacheAccessor:
    """Keeps the list of all genres in Redis."""

    KEY = "movies:genres"
    TIMEOUT = 60 * 60 * 24  # 24 hours

    @classmethod
    def get(cls) -> Optional[list[dict[str, Any]]]:
        """Return the saved list or None."""
        return cache.get(cls.KEY)

    @classmethod
    def set(cls, data: list[dict[str, Any]]) -> None:
        """Save the list in Redis."""
        cache.set(cls.KEY, data, timeout=cls.TIMEOUT)

    @classmethod
    def delete(cls) -> None:
        """Delete the list after a genre was changed."""
        cache.delete(cls.KEY)


class MovieDetailCacheAccessor:
    """Keeps the detail data of one movie in Redis."""

    KEY_PREFIX = "movies:movie"
    TIMEOUT = 60 * 60  # 1 hour

    @classmethod
    def make_key(cls, movie_id: int) -> str:
        """movies:movie:<movie_id>"""
        return f"{cls.KEY_PREFIX}:{movie_id}"

    @classmethod
    def get(cls, movie_id: int) -> Optional[dict[str, Any]]:
        """Return the saved movie data or None."""
        return cache.get(cls.make_key(movie_id))

    @classmethod
    def set(cls, movie_id: int, data: dict[str, Any]) -> None:
        """Save the movie data in Redis."""
        cache.set(cls.make_key(movie_id), data, timeout=cls.TIMEOUT)

    @classmethod
    def delete(cls, movie_id: int) -> None:
        """Delete the movie data after the movie was changed."""
        cache.delete(cls.make_key(movie_id))


class PopularMoviesCacheAccessor:
    """Keeps the list of the most popular movies in Redis."""

    KEY = "movies:popular"
    TIMEOUT = 60 * 30  # 30 minutes

    @classmethod
    def get(cls) -> Optional[list[dict[str, Any]]]:
        """Return the saved list or None."""
        return cache.get(cls.KEY)

    @classmethod
    def set(cls, data: list[dict[str, Any]]) -> None:
        """Save the list in Redis."""
        cache.set(cls.KEY, data, timeout=cls.TIMEOUT)

    @classmethod
    def delete(cls) -> None:
        """Delete the list after movies were changed."""
        cache.delete(cls.KEY)