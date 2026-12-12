from typing import Any

import requests
from django.conf import settings


class TMDBError(Exception):
    """TMDB did not answer or answered with an error."""


class TMDBClient:
    """Small client for the TMDB API."""

    BASE_URL = "https://api.themoviedb.org/3"
    TIMEOUT_SECONDS = 10
    LANGUAGE_CODES = {
        "en": "en-US",
        "ru": "ru-RU",
        "kk": "kk-KZ",
    }

    def get(self, path: str, params: dict[str, Any]) -> dict[str, Any]:
        """Send a GET request to TMDB and return the JSON answer."""
        try:
            response = requests.get(
                url=f"{self.BASE_URL}{path}",
                params={"api_key": settings.TMDB_API_KEY, **params},
                timeout=self.TIMEOUT_SECONDS,
            )
            response.raise_for_status()
        except requests.RequestException as error:
            raise TMDBError(str(error)) from error
        return response.json()

    def get_movie(self, tmdb_id: int, language: str) -> dict[str, Any]:
        """Return one movie with its credits in the given language."""
        return self.get(
            path=f"/movie/{tmdb_id}",
            params={
                "language": self.LANGUAGE_CODES[language],
                "append_to_response": "credits",
            },
        )

    def get_popular(self, page: int) -> dict[str, Any]:
        """Return one page of popular movies."""
        return self.get(path="/movie/popular", params={"page": page})
