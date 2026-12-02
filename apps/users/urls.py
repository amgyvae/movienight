from rest_framework.routers import DefaultRouter

from django.urls import path

from apps.users import views

router = DefaultRouter()
router.register('users', views.UserViewSet, basename='user')
router.register('friendships', views.FriendshipViewSet, basename='friendship')

urlpatterns = [
    path('auth/register/', views.RegisterView.as_view()),
    path('auth/token/', views.LimitedTokenObtainPairView.as_view()),
    path('auth/token/refresh/', views.RedisTokenRefreshView.as_view()),
    path('auth/logout/', views.LogoutView.as_view()),
    path('auth/request-otp/', views.RequestOtpView.as_view()),
    path('auth/verify-email/', views.VerifyEmailView.as_view()),
    path('users/me/', views.MeView.as_view()),
    path('friends/', views.FriendshipViewSet.as_view()),
    *router.urls,
]
