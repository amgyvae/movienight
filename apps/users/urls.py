from rest_framework.routers import DefaultRouter

from django.urls import path

from apps.users import views

router = DefaultRouter()
router.register('users', views.UserViewSet, basename='user')
router.register('friendships', views.FriendshipViewSet, basename='friendship')

urlpatterns = [
    path('auth/register/', views.RegisterView.as_view(), name='register'),
    path('auth/token/', views.LimitedTokenObtainPairView.as_view(), name='token'),
    path('auth/token/refresh/', views.RedisTokenRefreshView.as_view(), name='token-refresh'),
    path('auth/logout/', views.LogoutView.as_view(), name='logout'),
    path('auth/request-otp/', views.RequestOtpView.as_view(), name='request-otp'),
    path('auth/verify-email/', views.VerifyEmailView.as_view(), name='verify-email'),
    path('users/me/', views.MeView.as_view(), name='me'),
    path('friends/', views.FriendsListView.as_view(), name='friends'),
    *router.urls,
]
