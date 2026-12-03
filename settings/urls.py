from django.conf import settings
from django.conf.urls.i18n import i18n_patterns
from django.conf.urls.static import static
from django.contrib import admin
from django.urls import include, path
from django.utils.translation import gettext_lazy

urlpatterns = [
    path("api/users/", include("apps.users.urls")),
    path("api/movies/", include("apps.movies.urls")),
    path("api/preferences/", include("apps.preferences.urls")),
    path("api/rooms/", include("apps.rooms.urls")),
    path("api/voting/", include("apps.voting.urls")),
]

urlpatterns += i18n_patterns(
    path("admin/", admin.site.urls),
)

urlpatterns += [
    path("", include("apps.web.urls")),
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)

admin.site.site_header = gettext_lazy("Movie Night administration")
