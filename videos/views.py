"""Серверная логика приложения videos: список, детали, загрузка, лайки, комментарии, модерация."""

from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.exceptions import PermissionDenied
from django.db.models import Count, F, Q
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, reverse
from django.urls import reverse_lazy
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST
from django.views.generic import CreateView, DeleteView, DetailView, ListView, UpdateView

from .forms import BlockVideoForm, CommentForm, VideoForm
from .models import Comment, Like, Video
from .permissions import AdminRequiredMixin, AuthorOrAdminMixin, admin_required

User = get_user_model()

# ----------------------------------------------------------------------
# Вспомогательные функции
# ----------------------------------------------------------------------

# Аннотации для списков видео (используются property-сеттеры модели Video).
VIDEO_ANNOTATIONS = {
    "likes_count": Count(
        "likes", filter=Q(likes__value=Like.Value.LIKE), distinct=True
    ),
    "dislikes_count": Count(
        "likes", filter=Q(likes__value=Like.Value.DISLIKE), distinct=True
    ),
    "comments_count": Count(
        "comments", filter=Q(comments__is_deleted=False), distinct=True
    ),
}


def _safe_redirect(request, fallback_url):
    """Redirect на next из POST/GET, если он безопасен, иначе — на fallback_url."""
    next_url = request.POST.get("next") or request.GET.get("next")
    if next_url and url_has_allowed_host_and_scheme(
        url=next_url,
        allowed_hosts={request.get_host()},
        require_https=request.is_secure(),
    ):
        return redirect(next_url)
    return redirect(fallback_url)


def _is_ajax(request) -> bool:
    return request.headers.get("x-requested-with") == "XMLHttpRequest"


# ----------------------------------------------------------------------
# Публичный каталог видео
# ----------------------------------------------------------------------
class VideoListView(ListView):
    """Список опубликованных видео с поиском, сортировкой и пагинацией."""

    model = Video
    template_name = "videos/video_list.html"
    context_object_name = "videos"
    paginate_by = 9

    SORT_OPTIONS = {
        "new": "Новые",
        "likes": "Популярные",
        "views": "Просматриваемые",
    }
    DEFAULT_SORT = "new"

    def _get_filters(self):
        q = (self.request.GET.get("q") or "").strip()[:200]
        sort = self.request.GET.get("sort") or self.DEFAULT_SORT
        if sort not in self.SORT_OPTIONS:
            sort = self.DEFAULT_SORT
        return q, sort

    def get_queryset(self):
        q, sort = self._get_filters()
        queryset = (
            Video.objects.filter(status=Video.Status.PUBLISHED)
            .select_related("author")
            .annotate(**VIDEO_ANNOTATIONS)
        )
        if q:
            queryset = queryset.filter(
                Q(title__icontains=q) | Q(description__icontains=q)
            )
        if sort == "likes":
            queryset = queryset.order_by("-likes_count", "-created_at")
        elif sort == "views":
            queryset = queryset.order_by("-views_count", "-created_at")
        else:
            queryset = queryset.order_by("-created_at")
        return queryset

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        q, sort = self._get_filters()
        context["q"] = q
        context["sort"] = sort
        context["sort_options"] = self.SORT_OPTIONS
        context["total_count"] = context["paginator"].count
        return context


class VideoDetailView(DetailView):
    """Страница видео: счётчик просмотров, лайки, комментарии."""

    model = Video
    template_name = "videos/video_detail.html"
    context_object_name = "video"

    def get_queryset(self):
        user = self.request.user
        queryset = Video.objects.select_related("author", "blocked_by").annotate(
            **VIDEO_ANNOTATIONS
        )
        # Администратор видит любое видео (в том числе заблокированное).
        if user.is_authenticated and user.is_admin_role:
            return queryset
        # Автор видит свои видео в любом статусе.
        if user.is_authenticated:
            return queryset.filter(Q(status=Video.Status.PUBLISHED) | Q(author=user))
        # Остальные — только опубликованные (для чужого заблокированного будет 404).
        return queryset.filter(status=Video.Status.PUBLISHED)

    def get_object(self, queryset=None):
        video = super().get_object(queryset)
        self._increment_views(video)
        return video

    def _increment_views(self, video):
        """Инкремент просмотров через F() — один раз за сессию и не для автора."""
        request = self.request
        user = request.user
        if user.is_authenticated and video.author_id == user.pk:
            return
        session_key = f"viewed_{video.pk}"
        if session_key in request.session:
            return
        Video.objects.filter(pk=video.pk).update(views_count=F("views_count") + 1)
        request.session[session_key] = True
        video.views_count = (video.views_count or 0) + 1

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        video = self.object
        user = self.request.user

        context["comments"] = (
            video.comments.filter(is_deleted=False)
            .select_related("author")
            .order_by("created_at")
        )
        context["comment_form"] = CommentForm()

        user_like = None
        if user.is_authenticated:
            like = Like.objects.filter(video=video, user=user).only("value").first()
            user_like = like.value if like else None
        context["user_like"] = user_like

        context["can_manage"] = bool(
            user.is_authenticated
            and (user.is_admin_role or video.author_id == user.pk)
        )
        context["is_author"] = bool(
            user.is_authenticated and video.author_id == user.pk
        )
        return context


# ----------------------------------------------------------------------
# CRUD собственных видео
# ----------------------------------------------------------------------
class VideoCreateView(LoginRequiredMixin, CreateView):
    """Загрузка нового видео."""

    model = Video
    form_class = VideoForm
    template_name = "videos/video_form.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["form_title"] = "Загрузить видео"
        context["is_edit"] = False
        return context

    def form_valid(self, form):
        form.instance.author = self.request.user
        response = super().form_valid(form)
        messages.success(self.request, "Видео загружено")
        return response

    def get_success_url(self):
        return self.object.get_absolute_url()


class VideoUpdateView(LoginRequiredMixin, AuthorOrAdminMixin, UpdateView):
    """Редактирование видео автором или администратором."""

    model = Video
    form_class = VideoForm
    template_name = "videos/video_form.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["form_title"] = "Редактировать видео"
        context["is_edit"] = True
        return context

    def form_valid(self, form):
        response = super().form_valid(form)
        messages.success(self.request, "Изменения сохранены")
        return response

    def get_success_url(self):
        return self.object.get_absolute_url()


class VideoDeleteView(LoginRequiredMixin, AuthorOrAdminMixin, DeleteView):
    """Удаление видео автором или администратором."""

    model = Video
    template_name = "videos/video_confirm_delete.html"
    context_object_name = "video"
    success_url = reverse_lazy("videos:list")

    def form_valid(self, form):
        title = self.object.title
        response = super().form_valid(form)
        messages.success(self.request, f"Видео «{title}» удалено")
        return response


class MyVideoListView(LoginRequiredMixin, ListView):
    """Видео текущего пользователя (все статусы)."""

    template_name = "videos/my_videos.html"
    context_object_name = "videos"
    paginate_by = 9

    def get_queryset(self):
        return (
            Video.objects.filter(author=self.request.user)
            .select_related("author")
            .annotate(**VIDEO_ANNOTATIONS)
            .order_by("-created_at")
        )

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["total_count"] = context["paginator"].count
        return context


# ----------------------------------------------------------------------
# Лайки
# ----------------------------------------------------------------------
@require_POST
@login_required
def toggle_like(request, pk):
    """Поставить/снять лайк или дизлайк (toggle по значению value ∈ {1, -1})."""
    video = get_object_or_404(Video, pk=pk)

    try:
        value = int(request.POST.get("value", ""))
    except (TypeError, ValueError):
        value = 0

    if value not in (Like.Value.LIKE, Like.Value.DISLIKE):
        if _is_ajax(request):
            return JsonResponse(
                {"error": "Некорректное значение оценки."}, status=400
            )
        messages.error(request, "Некорректное значение оценки.")
        return _safe_redirect(request, video.get_absolute_url())

    like = Like.objects.filter(video=video, user=request.user).first()
    if like is None:
        Like.objects.create(video=video, user=request.user, value=value)
        user_like = value
    elif like.value == value:
        like.delete()  # повторный клик — снимаем оценку
        user_like = None
    else:
        like.value = value
        like.save(update_fields=["value"])
        user_like = value

    totals = video.likes.aggregate(
        likes=Count("id", filter=Q(value=Like.Value.LIKE)),
        dislikes=Count("id", filter=Q(value=Like.Value.DISLIKE)),
    )
    likes, dislikes = totals["likes"], totals["dislikes"]

    if _is_ajax(request):
        return JsonResponse(
            {"likes": likes, "dislikes": dislikes, "user_like": user_like}
        )
    return _safe_redirect(request, video.get_absolute_url() + "#like-box")


# ----------------------------------------------------------------------
# Комментарии
# ----------------------------------------------------------------------
@require_POST
@login_required
def add_comment(request, pk):
    """Добавить комментарий к видео."""
    video = get_object_or_404(Video, pk=pk)
    detail_url = reverse("videos:detail", kwargs={"pk": video.pk})
    form = CommentForm(request.POST)
    if form.is_valid():
        comment = form.save(commit=False)
        comment.video = video
        comment.author = request.user
        comment.save()
        messages.success(request, "Комментарий добавлен")
        return redirect(detail_url + "#comments")

    errors = "; ".join(
        error for field_errors in form.errors.values() for error in field_errors
    )
    messages.error(
        request,
        f"Не удалось добавить комментарий. {errors}" if errors else "Не удалось добавить комментарий.",
    )
    return _safe_redirect(request, detail_url + "#comments")


@require_POST
@login_required
def delete_comment(request, pk):
    """Физическое удаление комментария автором комментария или администратором."""
    comment = get_object_or_404(Comment.objects.select_related("video"), pk=pk)
    user = request.user
    if not (user.is_admin_role or comment.author_id == user.pk):
        raise PermissionDenied(
            "Удалить комментарий может только его автор или администратор."
        )
    video_id = comment.video_id
    comment.delete()
    messages.success(request, "Комментарий удалён")
    return redirect(reverse("videos:detail", kwargs={"pk": video_id}) + "#comments")


# ----------------------------------------------------------------------
# Админ-панель: модерация видео и пользователи
# ----------------------------------------------------------------------
class ManageVideoListView(AdminRequiredMixin, ListView):
    """Панель модерации: все видео, фильтр по статусу, поиск, сортировка по дате."""

    template_name = "videos/manage_video_list.html"
    context_object_name = "videos"
    paginate_by = 20

    STATUS_FILTERS = {
        "all": "Все",
        "published": "Опубликованные",
        "blocked": "Заблокированные",
    }
    DEFAULT_STATUS = "all"

    def _get_filters(self):
        status = self.request.GET.get("status") or self.DEFAULT_STATUS
        if status not in self.STATUS_FILTERS:
            status = self.DEFAULT_STATUS
        q = (self.request.GET.get("q") or "").strip()[:200]
        sort = self.request.GET.get("sort") or "new"
        if sort not in ("new", "old"):
            sort = "new"
        return status, q, sort

    def get_queryset(self):
        status, q, sort = self._get_filters()
        queryset = (
            Video.objects.select_related("author", "blocked_by")
            .annotate(**VIDEO_ANNOTATIONS)
        )
        if status == Video.Status.PUBLISHED:
            queryset = queryset.filter(status=Video.Status.PUBLISHED)
        elif status == Video.Status.BLOCKED:
            queryset = queryset.filter(status=Video.Status.BLOCKED)
        if q:
            queryset = queryset.filter(
                Q(title__icontains=q)
                | Q(description__icontains=q)
                | Q(author__username__icontains=q)
            )
        if sort == "old":
            queryset = queryset.order_by("created_at")
        else:
            queryset = queryset.order_by("-created_at")
        return queryset

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        status, q, sort = self._get_filters()
        page_obj = context["page_obj"]

        counts = Video.objects.aggregate(
            published_count=Count("id", filter=Q(status=Video.Status.PUBLISHED)),
            blocked_count=Count("id", filter=Q(status=Video.Status.BLOCKED)),
        )

        context["videos"] = page_obj
        context["page"] = page_obj
        context["status"] = status
        context["q"] = q
        context["sort"] = sort
        context["status_filters"] = self.STATUS_FILTERS
        context["published_count"] = counts["published_count"]
        context["blocked_count"] = counts["blocked_count"]
        context["total_count"] = counts["published_count"] + counts["blocked_count"]
        context["block_form"] = BlockVideoForm()
        context["form"] = context["block_form"]  # BlockVideoForm для формы блокировки
        return context


class ManageUserListView(AdminRequiredMixin, ListView):
    """Список пользователей для админ-панели."""

    template_name = "videos/manage_user_list.html"
    context_object_name = "users"
    paginate_by = 20

    def get_queryset(self):
        queryset = User.objects.annotate(videos_total=Count("videos", distinct=True))
        q = (self.request.GET.get("q") or "").strip()[:200]
        if q:
            queryset = queryset.filter(
                Q(username__icontains=q) | Q(email__icontains=q)
            )
        return queryset.order_by("-date_joined")

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["q"] = (self.request.GET.get("q") or "").strip()
        context["total_count"] = context["paginator"].count
        return context


@admin_required
@require_POST
def block_video(request, pk):
    """Заблокировать видео с указанием причины (только администратор)."""
    video = get_object_or_404(Video, pk=pk)
    fallback = reverse("videos:manage")
    form = BlockVideoForm(request.POST)
    if form.is_valid():
        video.block(request.user, form.cleaned_data["reason"])
        messages.success(request, f"Видео «{video.title}» заблокировано")
    else:
        messages.error(
            request, "Не удалось заблокировать видео: укажите причину блокировки."
        )
    return _safe_redirect(request, fallback)


@admin_required
@require_POST
def unblock_video(request, pk):
    """Снять блокировку с видео (только администратор)."""
    video = get_object_or_404(Video, pk=pk)
    video.unblock()
    messages.success(request, f"Видео «{video.title}» разблокировано")
    return _safe_redirect(request, reverse("videos:manage"))
