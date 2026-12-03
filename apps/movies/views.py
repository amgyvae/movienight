from typing import Any, Optional

from django.db.models import ProtectedError, QuerySet
from django.utils.translation import gettext
from rest_framework.decorators import action
from rest_framework.request import Request as DRFRequest
from rest_framework.response import Response as DRFResponse
from rest_framework.status import (
    HTTP_201_CREATED,
    HTTP_202_ACCEPTED,
    HTTP_204_NO_CONTENT,
    HTTP_400_BAD_REQUEST,
)
from rest_framework.viewsets import ViewSet

from apps.core.constants import RateLimitScope, RatePeriod
from apps.core.decorators import (
    find_queryset_object_by_query_pk,
    validate_serializer_data,
)
from apps.core.mixins import DRFResponseMixin
from apps.core.paginators import CustomPageNumberPagination
from apps.core.ratelimit import rate_limit
from apps.movies.caches import (
    GenreListCacheAccessor,
    MovieDetailCacheAccessor,
    PopularMoviesCacheAccessor,
)
from apps.movies.models import Genre, Movie, MovieCredit, Person
from apps.movies.permissions import CanImportMovies, IsStaffOrReadOnly
from apps.movies.serializers import (
    GenreCreateSerializer,
    GenreDetailSerializer,
    GenreListSerializer,
    GenreUpdateSerializer,
    MovieCreateSerializer,
    MovieCreditCreateSerializer,
    MovieCreditListSerializer,
    MovieCreditUpdateSerializer,
    MovieDetailSerializer,
    MovieImportSerializer,
    MovieListSerializer,
    MovieUpdateSerializer,
    PersonCreateSerializer,
    PersonDetailSerializer,
    PersonListSerializer,
    PersonUpdateSerializer,
)
from apps.movies.tasks import import_movie_from_tmdb


def get_protected_response() -> DRFResponse:
    """Answer 400 when the object is used by other tables and cannot be deleted."""
    return DRFResponse(
        data={"detail": gettext("This object is used by other data.")},
        status=HTTP_400_BAD_REQUEST,
    )


class GenreViewSet(DRFResponseMixin, ViewSet):
    """Genres: everybody reads, staff changes."""

    queryset = Genre.objects.all()
    permission_classes = (IsStaffOrReadOnly,)

    def list(self, request: DRFRequest, *args: Any, **kwargs: Any) -> DRFResponse:
        """Return all genres from Redis or from the database."""
        data: Optional[list[dict[str, Any]]] = GenreListCacheAccessor.get()
        if data is None:
            data = GenreListSerializer(self.queryset.order_by("name"), many=True).data
            GenreListCacheAccessor.set(data)
        return DRFResponse(data=data)

    @find_queryset_object_by_query_pk(queryset=queryset, entity_name="Genre")
    def retrieve(self, request: DRFRequest, *args: Any, **kwargs: Any) -> DRFResponse:
        """Return one genre."""
        return self.get_drf_response(
            request=request,
            data=kwargs["object"],
            serializer_class=GenreDetailSerializer,
        )

    @validate_serializer_data(serializer_class=GenreCreateSerializer)
    def create(self, request: DRFRequest, *args: Any, **kwargs: Any) -> DRFResponse:
        """Create a genre and reset the cached list."""
        genre: Genre = kwargs["serializer"].save()
        GenreListCacheAccessor.delete()
        return self.get_drf_response(
            request=request,
            data=genre,
            serializer_class=GenreDetailSerializer,
            status_code=HTTP_201_CREATED,
        )

    @find_queryset_object_by_query_pk(queryset=queryset, entity_name="Genre")
    @validate_serializer_data(serializer_class=GenreUpdateSerializer)
    def partial_update(
        self,
        request: DRFRequest,
        *args: Any,
        **kwargs: Any,
    ) -> DRFResponse:
        """Update a genre and reset the cached list."""
        self.check_object_permissions(request, kwargs["object"])
        genre: Genre = kwargs["serializer"].save()
        GenreListCacheAccessor.delete()
        return self.get_drf_response(
            request=request,
            data=genre,
            serializer_class=GenreDetailSerializer,
        )

    @find_queryset_object_by_query_pk(queryset=queryset, entity_name="Genre")
    def destroy(self, request: DRFRequest, *args: Any, **kwargs: Any) -> DRFResponse:
        """Delete a genre if nobody uses it."""
        genre: Genre = kwargs["object"]
        self.check_object_permissions(request, genre)
        try:
            genre.delete()
        except ProtectedError:
            return get_protected_response()
        GenreListCacheAccessor.delete()
        return DRFResponse(status=HTTP_204_NO_CONTENT)

    @action(
        methods=("GET",),
        detail=True,
        url_path="movies",
        url_name="movies",
    )
    @find_queryset_object_by_query_pk(queryset=queryset, entity_name="Genre")
    def movies(self, request: DRFRequest, *args: Any, **kwargs: Any) -> DRFResponse:
        """Return the movies of one genre, the most popular first."""
        genre: Genre = kwargs["object"]
        return self.get_drf_response(
            request=request,
            data=genre.movies.prefetch_related("genres").order_by("-popularity"),
            serializer_class=MovieListSerializer,
            many=True,
            paginator=CustomPageNumberPagination(),
        )


class PersonViewSet(DRFResponseMixin, ViewSet):
    """Actors and directors: everybody reads, staff changes."""

    queryset = Person.objects.all()
    permission_classes = (IsStaffOrReadOnly,)

    def list(self, request: DRFRequest, *args: Any, **kwargs: Any) -> DRFResponse:
        """Return people page by page. ?search= filters by name."""
        people: QuerySet[Person] = self.queryset.order_by("name")
        search: str = request.query_params.get("search", "")
        if search:
            people = people.filter(name__icontains=search)
        return self.get_drf_response(
            request=request,
            data=people,
            serializer_class=PersonListSerializer,
            many=True,
            paginator=CustomPageNumberPagination(),
        )

    @find_queryset_object_by_query_pk(queryset=queryset, entity_name="Person")
    def retrieve(self, request: DRFRequest, *args: Any, **kwargs: Any) -> DRFResponse:
        """Return one person."""
        return self.get_drf_response(
            request=request,
            data=kwargs["object"],
            serializer_class=PersonDetailSerializer,
        )

    @validate_serializer_data(serializer_class=PersonCreateSerializer)
    def create(self, request: DRFRequest, *args: Any, **kwargs: Any) -> DRFResponse:
        """Create a person."""
        return self.get_drf_response(
            request=request,
            data=kwargs["serializer"].save(),
            serializer_class=PersonDetailSerializer,
            status_code=HTTP_201_CREATED,
        )

    @find_queryset_object_by_query_pk(queryset=queryset, entity_name="Person")
    @validate_serializer_data(serializer_class=PersonUpdateSerializer)
    def partial_update(
        self,
        request: DRFRequest,
        *args: Any,
        **kwargs: Any,
    ) -> DRFResponse:
        """Update a person."""
        self.check_object_permissions(request, kwargs["object"])
        return self.get_drf_response(
            request=request,
            data=kwargs["serializer"].save(),
            serializer_class=PersonDetailSerializer,
        )

    @find_queryset_object_by_query_pk(queryset=queryset, entity_name="Person")
    def destroy(self, request: DRFRequest, *args: Any, **kwargs: Any) -> DRFResponse:
        """Delete a person if nobody uses it."""
        person: Person = kwargs["object"]
        self.check_object_permissions(request, person)
        try:
            person.delete()
        except ProtectedError:
            return get_protected_response()
        return DRFResponse(status=HTTP_204_NO_CONTENT)


class MovieViewSet(DRFResponseMixin, ViewSet):
    """Movies: catalog, popular, similar movies and import from TMDB."""

    POPULAR_LIMIT = 20
    SIMILAR_LIMIT = 10

    queryset = Movie.objects.prefetch_related("genres")
    permission_classes = (IsStaffOrReadOnly,)

    @rate_limit(scope=RateLimitScope.USER_OR_IP, limit=30, per=RatePeriod.MINUTE)
    def list(self, request: DRFRequest, *args: Any, **kwargs: Any) -> DRFResponse:
        """Return movies page by page. Filters: ?search=, ?genre=, ?year=."""
        movies: QuerySet[Movie] = self.queryset.order_by("-popularity")
        search: str = request.query_params.get("search", "")
        genre_id: str = request.query_params.get("genre", "")
        year: str = request.query_params.get("year", "")
        if search:
            movies = movies.filter(title__icontains=search)
        if genre_id.isdigit():
            movies = movies.filter(genres__id=genre_id)
        if year.isdigit():
            movies = movies.filter(year=year)
        return self.get_drf_response(
            request=request,
            data=movies,
            serializer_class=MovieListSerializer,
            many=True,
            paginator=CustomPageNumberPagination(),
        )

    @find_queryset_object_by_query_pk(queryset=queryset, entity_name="Movie")
    def retrieve(self, request: DRFRequest, *args: Any, **kwargs: Any) -> DRFResponse:
        """Return one movie from Redis or from the database."""
        movie: Movie = kwargs["object"]
        data: Optional[dict[str, Any]] = MovieDetailCacheAccessor.get(movie.id)
        if data is None:
            data = MovieDetailSerializer(movie).data
            MovieDetailCacheAccessor.set(movie.id, data)
        return DRFResponse(data=data)

    @validate_serializer_data(serializer_class=MovieCreateSerializer)
    def create(self, request: DRFRequest, *args: Any, **kwargs: Any) -> DRFResponse:
        """Create a movie by hand."""
        movie: Movie = kwargs["serializer"].save()
        PopularMoviesCacheAccessor.delete()
        return self.get_drf_response(
            request=request,
            data=movie,
            serializer_class=MovieDetailSerializer,
            status_code=HTTP_201_CREATED,
        )

    @find_queryset_object_by_query_pk(queryset=queryset, entity_name="Movie")
    @validate_serializer_data(serializer_class=MovieUpdateSerializer)
    def partial_update(
        self,
        request: DRFRequest,
        *args: Any,
        **kwargs: Any,
    ) -> DRFResponse:
        """Update a movie and reset its cache."""
        self.check_object_permissions(request, kwargs["object"])
        movie: Movie = kwargs["serializer"].save()
        MovieDetailCacheAccessor.delete(movie.id)
        PopularMoviesCacheAccessor.delete()
        return self.get_drf_response(
            request=request,
            data=movie,
            serializer_class=MovieDetailSerializer,
        )

    @find_queryset_object_by_query_pk(queryset=queryset, entity_name="Movie")
    def destroy(self, request: DRFRequest, *args: Any, **kwargs: Any) -> DRFResponse:
        """Delete a movie if nobody rated or voted for it."""
        movie: Movie = kwargs["object"]
        self.check_object_permissions(request, movie)
        movie_id: int = movie.id
        try:
            movie.delete()
        except ProtectedError:
            return get_protected_response()
        MovieDetailCacheAccessor.delete(movie_id)
        PopularMoviesCacheAccessor.delete()
        return DRFResponse(status=HTTP_204_NO_CONTENT)

    @action(
        methods=("GET",),
        detail=False,
        url_path="popular",
        url_name="popular",
    )
    @rate_limit(scope=RateLimitScope.USER_OR_IP, limit=20, per=RatePeriod.MINUTE)
    def popular(self, request: DRFRequest, *args: Any, **kwargs: Any) -> DRFResponse:
        """Return the most popular movies from Redis or from the database."""
        data: Optional[list[dict[str, Any]]] = PopularMoviesCacheAccessor.get()
        if data is None:
            movies = self.queryset.order_by("-popularity")[: self.POPULAR_LIMIT]
            data = MovieListSerializer(movies, many=True).data
            PopularMoviesCacheAccessor.set(data)
        return DRFResponse(data=data)

    @action(
        methods=("GET",),
        detail=True,
        url_path="similar",
        url_name="similar",
    )
    @rate_limit(scope=RateLimitScope.USER_OR_IP, limit=30, per=RatePeriod.MINUTE)
    @find_queryset_object_by_query_pk(queryset=queryset, entity_name="Movie")
    def similar(self, request: DRFRequest, *args: Any, **kwargs: Any) -> DRFResponse:
        """Return movies with the same genres."""
        movie: Movie = kwargs["object"]
        movies: QuerySet[Movie] = (
            self.queryset.filter(genres__in=movie.genres.all())
            .exclude(id=movie.id)
            .distinct()
            .order_by("-popularity")[: self.SIMILAR_LIMIT]
        )
        return self.get_drf_response(
            request=request,
            data=movies,
            serializer_class=MovieListSerializer,
            many=True,
        )

    @action(
        methods=("GET",),
        detail=True,
        url_path="credits",
        url_name="credits",
    )
    @find_queryset_object_by_query_pk(queryset=queryset, entity_name="Movie")
    def credits(self, request: DRFRequest, *args: Any, **kwargs: Any) -> DRFResponse:
        """Return the actors and directors of one movie."""
        movie: Movie = kwargs["object"]
        return self.get_drf_response(
            request=request,
            data=movie.credits.select_related("person").order_by("role", "order"),
            serializer_class=MovieCreditListSerializer,
            many=True,
        )

    @action(
        methods=("POST",),
        detail=False,
        url_path="import",
        url_name="import",
        permission_classes=(CanImportMovies,),
    )
    @rate_limit(scope=RateLimitScope.USER, limit=2, per=RatePeriod.MINUTE)
    @validate_serializer_data(serializer_class=MovieImportSerializer)
    def import_movie(
        self,
        request: DRFRequest,
        *args: Any,
        **kwargs: Any,
    ) -> DRFResponse:
        """Start loading a movie from TMDB in the background."""
        tmdb_id: int = kwargs["validated_data"]["tmdb_id"]
        import_movie_from_tmdb.delay(tmdb_id)
        return DRFResponse(
            data={"detail": gettext("The movie import has started.")},
            status=HTTP_202_ACCEPTED,
        )


class MovieCreditViewSet(DRFResponseMixin, ViewSet):
    """Credits (who played or directed in a movie): everybody reads, staff changes."""

    queryset = MovieCredit.objects.select_related("person")
    permission_classes = (IsStaffOrReadOnly,)

    def list(self, request: DRFRequest, *args: Any, **kwargs: Any) -> DRFResponse:
        """Return credits page by page. ?movie= filters by movie."""
        credits: QuerySet[MovieCredit] = self.queryset.order_by("movie_id", "order")
        movie_id: str = request.query_params.get("movie", "")
        if movie_id.isdigit():
            credits = credits.filter(movie_id=movie_id)
        return self.get_drf_response(
            request=request,
            data=credits,
            serializer_class=MovieCreditListSerializer,
            many=True,
            paginator=CustomPageNumberPagination(),
        )

    @find_queryset_object_by_query_pk(queryset=queryset, entity_name="Credit")
    def retrieve(self, request: DRFRequest, *args: Any, **kwargs: Any) -> DRFResponse:
        """Return one credit."""
        return self.get_drf_response(
            request=request,
            data=kwargs["object"],
            serializer_class=MovieCreditListSerializer,
        )

    @validate_serializer_data(serializer_class=MovieCreditCreateSerializer)
    def create(self, request: DRFRequest, *args: Any, **kwargs: Any) -> DRFResponse:
        """Add a person to a movie."""
        credit: MovieCredit = kwargs["serializer"].save()
        MovieDetailCacheAccessor.delete(credit.movie_id)
        return self.get_drf_response(
            request=request,
            data=credit,
            serializer_class=MovieCreditListSerializer,
            status_code=HTTP_201_CREATED,
        )

    @find_queryset_object_by_query_pk(queryset=queryset, entity_name="Credit")
    @validate_serializer_data(serializer_class=MovieCreditUpdateSerializer)
    def partial_update(
        self,
        request: DRFRequest,
        *args: Any,
        **kwargs: Any,
    ) -> DRFResponse:
        """Change the role or the order of a credit."""
        self.check_object_permissions(request, kwargs["object"])
        credit: MovieCredit = kwargs["serializer"].save()
        MovieDetailCacheAccessor.delete(credit.movie_id)
        return self.get_drf_response(
            request=request,
            data=credit,
            serializer_class=MovieCreditListSerializer,
        )

    @find_queryset_object_by_query_pk(queryset=queryset, entity_name="Credit")
    def destroy(self, request: DRFRequest, *args: Any, **kwargs: Any) -> DRFResponse:
        """Remove a person from a movie."""
        credit: MovieCredit = kwargs["object"]
        self.check_object_permissions(request, credit)
        credit.delete()
        MovieDetailCacheAccessor.delete(credit.movie_id)
        return DRFResponse(status=HTTP_204_NO_CONTENT)