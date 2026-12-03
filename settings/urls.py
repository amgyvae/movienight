from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.urls import include, path

urlpatterns = [
    path('admin/', admin.site.urls),

    path('api/', include('apps.users.urls')),
    path('api/movies/', include('apps.movies.urls')),
    path('api/preferences/', include('apps.preferences.urls')),
    # path('api/', include('apps.rooms.urls')),
    # path('api/', include('apps.voting.urls')),

    path('', include('apps.web.urls')),
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)