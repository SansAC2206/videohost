from django.conf import settings
from django.db import models
from django.db.models import Count, Q
from django.urls import reverse
from django.utils import timezone


class Video(models.Model):
    """Видеоролик, загруженный пользователем."""

    class Status(models.TextChoices):
        PUBLISHED = "published", "Опубликовано"
        BLOCKED = "blocked", "Заблокировано"

    title = models.CharField("Название", max_length=200)
    description = models.TextField("Описание", blank=True)
    author = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="videos",
        verbose_name="Автор",
    )
    file = models.FileField(
        "Видеофайл",
        upload_to="videos/%Y/%m/",
        blank=True,
    )
    thumbnail = models.ImageField(
        "Превью",
        upload_to="thumbnails/%Y/%m/",
        blank=True,
        null=True,
    )
    created_at = models.DateTimeField("Дата загрузки", auto_now_add=True)
    updated_at = models.DateTimeField("Дата обновления", auto_now=True)
    views_count = models.PositiveIntegerField("Просмотры", default=0)
    status = models.CharField(
        "Статус",
        max_length=20,
        choices=Status.choices,
        default=Status.PUBLISHED,
    )
    block_reason = models.TextField("Причина блокировки", blank=True)
    blocked_at = models.DateTimeField("Заблокировано", null=True, blank=True)
    blocked_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="blocked_videos",
        verbose_name="Кем заблокировано",
    )

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "Видео"
        verbose_name_plural = "Видео"
        indexes = [
            models.Index(fields=["status", "-created_at"]),
        ]

    def __str__(self):
        return self.title

    def get_absolute_url(self):
        return reverse("videos:detail", kwargs={"pk": self.pk})

    # ------------------------------------------------------------------
    # Статус
    # ------------------------------------------------------------------
    @property
    def is_blocked(self) -> bool:
        """True, если видео заблокировано администратором."""
        return self.status == self.Status.BLOCKED

    def block(self, by=None, reason=""):
        """Заблокировать видео с указанием причины."""
        self.status = self.Status.BLOCKED
        self.block_reason = reason or ""
        self.blocked_at = timezone.now()
        self.blocked_by = by if getattr(by, "pk", None) else None
        self.save(update_fields=["status", "block_reason", "blocked_at", "blocked_by", "updated_at"])
        return self

    def unblock(self):
        """Снять блокировку с видео."""
        self.status = self.Status.PUBLISHED
        self.block_reason = ""
        self.blocked_at = None
        self.blocked_by = None
        self.save(update_fields=["status", "block_reason", "blocked_at", "blocked_by", "updated_at"])
        return self

    # ------------------------------------------------------------------
    # Лайки / рейтинг (значения кешируются аннотациями queryset-ов)
    # ------------------------------------------------------------------
    @property
    def likes_count(self) -> int:
        cached = self.__dict__.get("_likes_count")
        if cached is not None:
            return cached
        return self.likes.filter(value=Like.Value.LIKE).count()

    @likes_count.setter
    def likes_count(self, value):
        # Позволяет аннотировать queryset полем likes_count.
        self.__dict__["_likes_count"] = value

    @property
    def dislikes_count(self) -> int:
        cached = self.__dict__.get("_dislikes_count")
        if cached is not None:
            return cached
        return self.likes.filter(value=Like.Value.DISLIKE).count()

    @dislikes_count.setter
    def dislikes_count(self, value):
        self.__dict__["_dislikes_count"] = value

    @property
    def comments_count(self) -> int:
        cached = self.__dict__.get("_comments_count")
        if cached is not None:
            return cached
        return self.comments.filter(is_deleted=False).count()

    @comments_count.setter
    def comments_count(self, value):
        self.__dict__["_comments_count"] = value

    @property
    def rating(self) -> int:
        """Рейтинг в процентах: доля положительных оценок от всех оценок (0–100)."""
        cached = self.__dict__.get("_rating_cache")
        if cached is not None:
            return cached
        likes = self.__dict__.get("_likes_count")
        dislikes = self.__dict__.get("_dislikes_count")
        if likes is None or dislikes is None:
            totals = self.likes.aggregate(
                likes=Count("id", filter=Q(value=Like.Value.LIKE)),
                dislikes=Count("id", filter=Q(value=Like.Value.DISLIKE)),
            )
            likes = totals["likes"]
            dislikes = totals["dislikes"]
        total = likes + dislikes
        if not total:
            return 0
        return round(likes * 100 / total)

    @rating.setter
    def rating(self, value):
        self.__dict__["_rating_cache"] = value


class Like(models.Model):
    """Оценка видео пользователем: +1 (нравится) или -1 (не нравится)."""

    class Value(models.IntegerChoices):
        LIKE = 1, "Нравится"
        DISLIKE = -1, "Не нравится"

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="likes",
        verbose_name="Пользователь",
    )
    video = models.ForeignKey(
        Video,
        on_delete=models.CASCADE,
        related_name="likes",
        verbose_name="Видео",
    )
    value = models.SmallIntegerField("Оценка", choices=Value.choices)
    created_at = models.DateTimeField("Дата", auto_now_add=True)

    class Meta:
        verbose_name = "Лайк"
        verbose_name_plural = "Лайки"
        unique_together = ("user", "video")
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.user} → {self.video} ({self.get_value_display()})"


class Comment(models.Model):
    """Комментарий к видео."""

    video = models.ForeignKey(
        Video,
        on_delete=models.CASCADE,
        related_name="comments",
        verbose_name="Видео",
    )
    author = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="comments",
        verbose_name="Автор",
    )
    text = models.TextField("Текст комментария")
    created_at = models.DateTimeField("Дата", auto_now_add=True)
    is_deleted = models.BooleanField("Удалён", default=False)

    class Meta:
        # Вывод в шаблоне — по возрастанию (сначала старые).
        ordering = ["created_at"]
        verbose_name = "Комментарий"
        verbose_name_plural = "Комментарии"

    def __str__(self):
        return f"{self.author}: {self.text[:40]}"
