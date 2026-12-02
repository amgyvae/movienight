from django.urls import path

from apps.web import views

app_name = 'web'

urlpatterns = [
    path('', views.home, name='home'),
    path('movies/', views.movie_list, name='movies'),
    path('movies/<int:pk>/', views.movie_detail, name='movie'),
    path('rooms/', views.room_list, name='rooms'),
    path('rooms/<str:code>/', views.room_detail, name='room'),
]
