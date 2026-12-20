from django.urls import path

from . import views

app_name = "videos"

urlpatterns = [
    # Публичный каталог
    path("", views.VideoListView.as_view(), name="list"),
    # Собственные видео
    path("upload/", views.VideoCreateView.as_view(), name="create"),
    path("my/", views.MyVideoListView.as_view(), name="my"),
    # Админ-панель (модерация)
    path("manage/", views.ManageVideoListView.as_view(), name="manage"),
    path("manage/users/", views.ManageUserListView.as_view(), name="manage_users"),
    path("manage/<int:pk>/block/", views.block_video, name="block"),
    path("manage/<int:pk>/unblock/", views.unblock_video, name="unblock"),
    # Детальная страница и CRUD
    path("<int:pk>/", views.VideoDetailView.as_view(), name="detail"),
    path("<int:pk>/edit/", views.VideoUpdateView.as_view(), name="update"),
    path("<int:pk>/delete/", views.VideoDeleteView.as_view(), name="delete"),
    # Оценки и комментарии
    path("<int:pk>/like/", views.toggle_like, name="like"),
    path("<int:pk>/comment/", views.add_comment, name="add_comment"),
    path("comment/<int:pk>/delete/", views.delete_comment, name="delete_comment"),
]
