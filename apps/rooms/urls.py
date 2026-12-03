from django.urls import include, path
from rest_framework.routers import DefaultRouter

from apps.rooms.views import RoomMemberViewSet, RoomViewSet

router = DefaultRouter(trailing_slash=False)
router.register(prefix="rooms", viewset=RoomViewSet, basename="room")
router.register(prefix="members", viewset=RoomMemberViewSet, basename="room-member")

urlpatterns = [
    path("v1/", include(router.urls)),
]
