from django.urls import include, path
from rest_framework.routers import DefaultRouter

from apps.users.views import FriendshipViewSet, UserViewSet

router = DefaultRouter(trailing_slash=False)
router.register(prefix="users", viewset=UserViewSet, basename="user")
router.register(prefix="friendships", viewset=FriendshipViewSet, basename="friendship")

urlpatterns = [
    path("v1/", include(router.urls)),
]
