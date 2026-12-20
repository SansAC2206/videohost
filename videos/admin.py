from django.contrib import admin
from django.utils import timezone

from .models import Comment, Like, Video

DEFAULT_BLOCK_REASON = "Нарушение правил сообщества"


@admin.register(Video)
class VideoAdmin(admin.ModelAdmin):
    list_display = ("title", "author", "status", "views_count", "created_at")
    list_filter = ("status", "created_at")
    search_fields = ("title", "author__username")
    date_hierarchy = "created_at"
    readonly_fields = ("created_at", "updated_at", "blocked_at", "blocked_by", "views_count")
    list_select_related = ("author", "blocked_by")
    actions = ("block_videos", "unblock_videos")

    fieldsets = (
        ("Основное", {"fields": ("title", "description", "author")}),
        ("Файлы", {"fields": ("file", "thumbnail")}),
        ("Статистика", {"fields": ("views_count", "created_at", "updated_at")}),
        ("Модерация", {"fields": ("status", "block_reason", "blocked_at", "blocked_by")}),
    )

    @admin.action(description="Заблокировать выбранные видео")
    def block_videos(self, request, queryset):
        reason = (request.POST.get("block_reason") or DEFAULT_BLOCK_REASON).strip()
        blocked = 0
        for video in queryset:
            video.block(request.user, reason)
            blocked += 1
        self.message_user(request, f"Заблокировано видео: {blocked} (причина: «{reason}»).")

    @admin.action(description="Разблокировать выбранные видео")
    def unblock_videos(self, request, queryset):
        unblocked = 0
        for video in queryset:
            video.unblock()
            unblocked += 1
        self.message_user(request, f"Разблокировано видео: {unblocked}.")

    def save_model(self, request, obj, form, change):
        if obj.status == Video.Status.BLOCKED and obj.blocked_at is None:
            obj.blocked_at = timezone.now()
            obj.blocked_by = obj.blocked_by or request.user
        super().save_model(request, obj, form, change)


@admin.register(Comment)
class CommentAdmin(admin.ModelAdmin):
    list_display = ("author", "video", "short_text", "created_at", "is_deleted")
    list_filter = ("is_deleted", "created_at")
    search_fields = ("text", "author__username", "video__title")
    list_select_related = ("author", "video")

    @admin.display(description="Текст")
    def short_text(self, obj):
        return obj.text[:60] + ("…" if len(obj.text) > 60 else "")


@admin.register(Like)
class LikeAdmin(admin.ModelAdmin):
    list_display = ("user", "video", "value", "created_at")
    list_filter = ("value", "created_at")
    search_fields = ("user__username", "video__title")
    list_select_related = ("user", "video")
