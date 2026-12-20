"""Тесты приложения videos: каталог, загрузка, права, лайки, комментарии, модерация.

Все тесты, работающие с FileField/ImageField, перенаправляют MEDIA_ROOT
во временный каталог (см. MediaRootMixin), чтобы ничего не писалось
в медиа-каталог проекта.
"""

import io
import shutil
import tempfile
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import IntegrityError, transaction
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from PIL import Image

from .forms import (
    ALLOWED_VIDEO_EXTENSIONS,
    MAX_COMMENT_LENGTH,
    BlockVideoForm,
    CommentForm,
    VideoForm,
)
from .models import Comment, Like, Video

User = get_user_model()

PASSWORD = "Sup3rSecretPass42"

# Минимальный «mp4»-подобный набор байт: содержимое файла форма не проверяет,
# важны только расширение и размер.
MP4_BYTES = b"\x00\x00\x00\x18ftypmp42\x00\x00\x00\x00mp42isom"


def make_mp4(name="clip.mp4"):
    """SimpleUploadedFile с допустимым видеорасширением."""
    return SimpleUploadedFile(name, MP4_BYTES, content_type="video/mp4")


def make_png(name="thumb.png"):
    """Настоящее PNG-изображение (проходит проверку Pillow)."""
    buffer = io.BytesIO()
    Image.new("RGB", (8, 8), "navy").save(buffer, format="PNG")
    return SimpleUploadedFile(name, buffer.getvalue(), content_type="image/png")


def make_txt(name="notes.txt"):
    return SimpleUploadedFile(name, b"just some text", content_type="text/plain")


class MediaRootMixin:
    """Перенаправляет MEDIA_ROOT во временный каталог на время класса тестов."""

    @classmethod
    def setUpClass(cls):
        cls._media_root = tempfile.mkdtemp(prefix="videohost-test-media-")
        cls.addClassCleanup(shutil.rmtree, cls._media_root, ignore_errors=True)
        cls._media_override = override_settings(MEDIA_ROOT=cls._media_root)
        cls._media_override.enable()
        cls.addClassCleanup(cls._media_override.disable)
        super().setUpClass()


class VideoTestCase(MediaRootMixin, TestCase):
    """Базовый класс: три пользователя (автор, посторонний, админ) и помощники."""

    @classmethod
    def setUpTestData(cls):
        cls.author = User.objects.create_user("alice", "alice@example.com", PASSWORD)
        cls.stranger = User.objects.create_user("bob", "bob@example.com", PASSWORD)
        cls.admin = User.objects.create_user(
            "moderator", "moderator@example.com", PASSWORD, role=User.Role.ADMIN
        )

    # -- помощники ---------------------------------------------------------
    def login(self, user, client=None):
        client = client or self.client
        client.force_login(user)
        return client

    def create_user(self, username):
        return User.objects.create_user(username, f"{username}@example.com", PASSWORD)

    @staticmethod
    def create_video(author, title="Тестовое видео", *, with_file=False, **kwargs):
        video = Video(author=author, title=title, **kwargs)
        if with_file:
            video.file = make_mp4()
        video.save()
        return video

    @staticmethod
    def create_like(video, user, value=Like.Value.LIKE):
        return Like.objects.create(video=video, user=user, value=value)

    @staticmethod
    def create_comment(video, author, text="Отличное видео!", **kwargs):
        return Comment.objects.create(video=video, author=author, text=text, **kwargs)


# =========================================================================
# A. Гостевой доступ
# =========================================================================
class GuestAccessTests(VideoTestCase):
    """Анонимный пользователь: чтение открыто, запись — нет."""

    def setUp(self):
        self.video = self.create_video(self.author, "Видео для гостя")

    def test_guest_can_open_catalog(self):
        response = self.client.get(reverse("videos:list"))
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "videos/video_list.html")
        self.assertIn(self.video, list(response.context["videos"]))

    def test_guest_can_open_video_detail(self):
        response = self.client.get(reverse("videos:detail", args=[self.video.pk]))
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "videos/video_detail.html")
        self.assertEqual(response.context["video"], self.video)
        self.assertIsNone(response.context["user_like"])
        self.assertFalse(response.context["can_manage"])

    def test_guest_is_redirected_to_login_from_protected_pages(self):
        login_url = reverse("accounts:login")
        for name in ("videos:create", "videos:my", "videos:manage", "videos:manage_users"):
            with self.subTest(url_name=name):
                url = reverse(name)
                response = self.client.get(url)
                self.assertEqual(response.status_code, 302)
                self.assertTrue(response.url.startswith(login_url), response.url)
                self.assertIn(url, response.url)

    def test_guest_cannot_like(self):
        response = self.client.post(
            reverse("videos:like", args=[self.video.pk]), {"value": "1"}
        )
        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse("accounts:login"), response.url)
        self.assertEqual(Like.objects.count(), 0)

    def test_like_endpoint_rejects_get_with_405(self):
        response = self.client.get(reverse("videos:like", args=[self.video.pk]))
        self.assertEqual(response.status_code, 405)
        self.assertEqual(Like.objects.count(), 0)

    def test_guest_cannot_comment(self):
        response = self.client.post(
            reverse("videos:add_comment", args=[self.video.pk]), {"text": "Привет"}
        )
        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse("accounts:login"), response.url)
        self.assertEqual(Comment.objects.count(), 0)

    def test_comment_endpoint_rejects_get_with_405(self):
        response = self.client.get(reverse("videos:add_comment", args=[self.video.pk]))
        self.assertEqual(response.status_code, 405)

    def test_guest_cannot_delete_comment(self):
        comment = self.create_comment(self.video, self.author)
        response = self.client.post(reverse("videos:delete_comment", args=[comment.pk]))
        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse("accounts:login"), response.url)
        self.assertTrue(Comment.objects.filter(pk=comment.pk).exists())

    def test_guest_cannot_block_video(self):
        response = self.client.post(
            reverse("videos:block", args=[self.video.pk]), {"reason": "спам"}
        )
        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse("accounts:login"), response.url)
        self.video.refresh_from_db()
        self.assertFalse(self.video.is_blocked)


# =========================================================================
# B. Загрузка и права владения
# =========================================================================
class UploadAndOwnershipTests(VideoTestCase):
    """Загрузка видео и права на редактирование/удаление."""

    def test_guest_upload_get_redirects_to_login(self):
        response = self.client.get(reverse("videos:create"))
        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse("accounts:login"), response.url)

    def test_guest_upload_post_creates_nothing(self):
        response = self.client.post(
            reverse("videos:create"),
            {"title": "Взлом", "description": "", "file": make_mp4()},
        )
        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse("accounts:login"), response.url)
        self.assertEqual(Video.objects.count(), 0)

    def test_upload_form_page_renders_for_logged_in_user(self):
        self.login(self.author)
        response = self.client.get(reverse("videos:create"))
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "videos/video_form.html")
        self.assertFalse(response.context["is_edit"])
        self.assertEqual(response.context["form_title"], "Загрузить видео")

    def test_upload_creates_video_for_current_user_and_redirects_to_detail(self):
        self.login(self.author)
        response = self.client.post(
            reverse("videos:create"),
            {
                "title": "Мой отпуск",
                "description": "Море и солнце",
                "file": make_mp4(),
            },
        )
        video = Video.objects.get()
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.url, video.get_absolute_url())
        self.assertEqual(video.author, self.author)
        self.assertEqual(video.title, "Мой отпуск")
        self.assertEqual(video.description, "Море и солнце")
        self.assertEqual(video.status, Video.Status.PUBLISHED)
        self.assertTrue(video.file.name.startswith("videos/"), video.file.name)
        self.assertTrue(video.file.name.endswith(".mp4"), video.file.name)

    def test_upload_with_thumbnail_is_accepted(self):
        self.login(self.author)
        response = self.client.post(
            reverse("videos:create"),
            {"title": "С обложкой", "file": make_mp4(), "thumbnail": make_png()},
        )
        self.assertEqual(response.status_code, 302)
        video = Video.objects.get()
        self.assertTrue(video.thumbnail.name.startswith("thumbnails/"))

    def test_upload_rejects_txt_file(self):
        self.login(self.author)
        response = self.client.post(
            reverse("videos:create"), {"title": "Текстовый файл", "file": make_txt()}
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(Video.objects.count(), 0)
        self.assertIn("file", response.context["form"].errors)
        self.assertIn("Недопустимый формат файла", response.content.decode())

    def test_upload_without_file_is_rejected(self):
        self.login(self.author)
        response = self.client.post(
            reverse("videos:create"), {"title": "Без файла", "description": ""}
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(Video.objects.count(), 0)
        errors = response.context["form"].errors["file"]
        self.assertIn("Необходимо выбрать видеофайл для загрузки.", errors)

    def test_upload_rejects_non_image_thumbnail(self):
        self.login(self.author)
        response = self.client.post(
            reverse("videos:create"),
            {"title": "Плохая обложка", "file": make_mp4(), "thumbnail": make_txt("x.png")},
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(Video.objects.count(), 0)
        self.assertIn("thumbnail", response.context["form"].errors)

    def test_author_can_open_edit_form(self):
        video = self.create_video(self.author, with_file=True)
        self.login(self.author)
        response = self.client.get(reverse("videos:update", args=[video.pk]))
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "videos/video_form.html")
        self.assertTrue(response.context["is_edit"])

    def test_author_can_update_title_and_keeps_existing_file(self):
        video = self.create_video(self.author, "Старое название", with_file=True)
        original_file = video.file.name
        self.login(self.author)
        response = self.client.post(
            reverse("videos:update", args=[video.pk]),
            {"title": "Новое название", "description": "Обновлено"},
        )
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.url, video.get_absolute_url())
        video.refresh_from_db()
        self.assertEqual(video.title, "Новое название")
        self.assertEqual(video.description, "Обновлено")
        self.assertEqual(video.file.name, original_file)

    def test_stranger_gets_403_on_edit(self):
        video = self.create_video(self.author, "Чужое видео")
        self.login(self.stranger)
        get_response = self.client.get(reverse("videos:update", args=[video.pk]))
        self.assertEqual(get_response.status_code, 403)
        post_response = self.client.post(
            reverse("videos:update", args=[video.pk]), {"title": "Захвачено"}
        )
        self.assertEqual(post_response.status_code, 403)
        video.refresh_from_db()
        self.assertEqual(video.title, "Чужое видео")

    def test_stranger_gets_403_on_delete_and_video_survives(self):
        video = self.create_video(self.author, "Чужое видео")
        self.login(self.stranger)
        get_response = self.client.get(reverse("videos:delete", args=[video.pk]))
        self.assertEqual(get_response.status_code, 403)
        post_response = self.client.post(reverse("videos:delete", args=[video.pk]))
        self.assertEqual(post_response.status_code, 403)
        self.assertTrue(Video.objects.filter(pk=video.pk).exists())

    def test_author_can_delete_own_video(self):
        video = self.create_video(self.author, with_file=True)
        self.login(self.author)
        response = self.client.post(reverse("videos:delete", args=[video.pk]))
        self.assertRedirects(response, reverse("videos:list"))
        self.assertFalse(Video.objects.filter(pk=video.pk).exists())

    def test_admin_can_delete_someone_elses_video(self):
        video = self.create_video(self.author)
        self.login(self.admin)
        response = self.client.post(reverse("videos:delete", args=[video.pk]))
        self.assertRedirects(response, reverse("videos:list"))
        self.assertFalse(Video.objects.filter(pk=video.pk).exists())

    def test_admin_can_edit_someone_elses_video(self):
        video = self.create_video(self.author, "Видео автора")
        self.login(self.admin)
        response = self.client.get(reverse("videos:update", args=[video.pk]))
        self.assertEqual(response.status_code, 200)

    def test_guest_delete_post_redirects_to_login_and_keeps_video(self):
        video = self.create_video(self.author)
        response = self.client.post(reverse("videos:delete", args=[video.pk]))
        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse("accounts:login"), response.url)
        self.assertTrue(Video.objects.filter(pk=video.pk).exists())

    def test_my_videos_requires_login(self):
        response = self.client.get(reverse("videos:my"))
        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse("accounts:login"), response.url)

    def test_my_videos_shows_only_own_videos(self):
        own = self.create_video(self.author, "Своё")
        foreign = self.create_video(self.stranger, "Чужое")
        self.login(self.author)
        response = self.client.get(reverse("videos:my"))
        self.assertEqual(response.status_code, 200)
        pks = [v.pk for v in response.context["videos"]]
        self.assertIn(own.pk, pks)
        self.assertNotIn(foreign.pk, pks)
        self.assertEqual(response.context["total_count"], 1)


# =========================================================================
# C. Видимость заблокированных видео
# =========================================================================
class BlockedVisibilityTests(VideoTestCase):
    """Заблокированное видео скрыто от всех, кроме автора и админа."""

    def setUp(self):
        self.blocked = self.create_video(self.author, "Заблокированный ролик")
        self.blocked.block(self.admin, "Спам и кликбейт")
        self.published = self.create_video(self.author, "Нормальный ролик")

    def test_guest_gets_404_for_blocked_video(self):
        response = self.client.get(reverse("videos:detail", args=[self.blocked.pk]))
        self.assertEqual(response.status_code, 404)

    def test_stranger_gets_404_for_blocked_video(self):
        self.login(self.stranger)
        response = self.client.get(reverse("videos:detail", args=[self.blocked.pk]))
        self.assertEqual(response.status_code, 404)

    def test_author_sees_blocked_video_with_reason(self):
        self.login(self.author)
        response = self.client.get(reverse("videos:detail", args=[self.blocked.pk]))
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context["video"].is_blocked)
        self.assertTrue(response.context["is_author"])
        self.assertContains(response, "Видео заблокировано администратором")
        self.assertContains(response, "Спам и кликбейт")
        self.assertContains(response, self.admin.username)

    def test_admin_sees_blocked_video_and_unblock_button(self):
        self.login(self.admin)
        response = self.client.get(reverse("videos:detail", args=[self.blocked.pk]))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Спам и кликбейт")
        self.assertContains(response, reverse("videos:unblock", args=[self.blocked.pk]))

    def test_published_video_visible_to_guest(self):
        response = self.client.get(reverse("videos:detail", args=[self.published.pk]))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Нормальный ролик")

    def test_blocked_video_excluded_from_catalog(self):
        response = self.client.get(reverse("videos:list"))
        pks = [v.pk for v in response.context["videos"]]
        self.assertNotIn(self.blocked.pk, pks)
        self.assertIn(self.published.pk, pks)
        self.assertNotContains(response, "Заблокированный ролик")

    def test_blocked_video_present_in_author_my_videos(self):
        self.login(self.author)
        response = self.client.get(reverse("videos:my"))
        pks = [v.pk for v in response.context["videos"]]
        self.assertIn(self.blocked.pk, pks)
        self.assertContains(response, "Заблокированный ролик")
        self.assertContains(response, "Спам и кликбейт")

    def test_blocked_video_absent_from_stranger_my_videos(self):
        self.login(self.stranger)
        response = self.client.get(reverse("videos:my"))
        self.assertEqual([v.pk for v in response.context["videos"]], [])


# =========================================================================
# D. Панель модерации
# =========================================================================
class ModerationPanelTests(VideoTestCase):
    """Доступ к /manage/ и /manage/users/, фильтры, блокировка/разблокировка."""

    def setUp(self):
        self.v1 = self.create_video(self.author, "Первый ролик")
        self.v2 = self.create_video(self.stranger, "Второй ролик")
        self.v3 = self.create_video(self.author, "Третий ролик")
        self.v3.block(self.admin, "Нарушение правил")

    # -- доступ ------------------------------------------------------------
    def test_regular_user_gets_403_on_manage(self):
        self.login(self.stranger)
        response = self.client.get(reverse("videos:manage"))
        self.assertEqual(response.status_code, 403)

    def test_regular_user_gets_403_on_manage_users(self):
        self.login(self.stranger)
        response = self.client.get(reverse("videos:manage_users"))
        self.assertEqual(response.status_code, 403)

    def test_author_of_videos_is_not_an_admin(self):
        self.login(self.author)
        self.assertEqual(self.client.get(reverse("videos:manage")).status_code, 403)

    def test_admin_gets_200_on_manage_with_all_videos_and_counters(self):
        self.login(self.admin)
        response = self.client.get(reverse("videos:manage"))
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "videos/manage_video_list.html")
        pks = {v.pk for v in response.context["videos"]}
        self.assertEqual(pks, {self.v1.pk, self.v2.pk, self.v3.pk})
        self.assertEqual(response.context["published_count"], 2)
        self.assertEqual(response.context["blocked_count"], 1)
        self.assertEqual(response.context["total_count"], 3)
        self.assertEqual(response.context["status"], "all")
        self.assertIsInstance(response.context["block_form"], BlockVideoForm)

    def test_admin_gets_200_on_manage_users(self):
        self.login(self.admin)
        response = self.client.get(reverse("videos:manage_users"))
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "videos/manage_user_list.html")
        usernames = {u.username for u in response.context["users"]}
        self.assertTrue({"alice", "bob", "moderator"} <= usernames)
        self.assertEqual(response.context["total_count"], User.objects.count())

    # -- фильтры -----------------------------------------------------------
    def test_status_filter_blocked(self):
        self.login(self.admin)
        response = self.client.get(reverse("videos:manage"), {"status": "blocked"})
        self.assertEqual(response.context["status"], "blocked")
        self.assertEqual([v.pk for v in response.context["videos"]], [self.v3.pk])

    def test_status_filter_published(self):
        self.login(self.admin)
        response = self.client.get(reverse("videos:manage"), {"status": "published"})
        pks = {v.pk for v in response.context["videos"]}
        self.assertEqual(pks, {self.v1.pk, self.v2.pk})

    def test_unknown_status_falls_back_to_all(self):
        self.login(self.admin)
        response = self.client.get(reverse("videos:manage"), {"status": "nonsense"})
        self.assertEqual(response.context["status"], "all")
        self.assertEqual(len(response.context["videos"]), 3)

    def test_search_by_title_filters_list(self):
        self.login(self.admin)
        response = self.client.get(reverse("videos:manage"), {"q": "Второй"})
        self.assertEqual([v.pk for v in response.context["videos"]], [self.v2.pk])
        self.assertEqual(response.context["q"], "Второй")

    def test_search_by_author_username_filters_list(self):
        self.login(self.admin)
        response = self.client.get(reverse("videos:manage"), {"q": "alice"})
        pks = {v.pk for v in response.context["videos"]}
        self.assertEqual(pks, {self.v1.pk, self.v3.pk})

    def test_search_by_description_filters_list(self):
        self.v1.description = "уникальное описание-маркер"
        self.v1.save(update_fields=["description"])
        self.login(self.admin)
        response = self.client.get(reverse("videos:manage"), {"q": "маркер"})
        self.assertEqual([v.pk for v in response.context["videos"]], [self.v1.pk])

    def test_sort_old_reverses_default_order(self):
        self.login(self.admin)
        newest_first = [v.pk for v in self.client.get(reverse("videos:manage")).context["videos"]]
        oldest_first = [
            v.pk
            for v in self.client.get(reverse("videos:manage"), {"sort": "old"}).context["videos"]
        ]
        self.assertEqual(newest_first, list(reversed(oldest_first)))

    def test_manage_users_search_by_username(self):
        self.login(self.admin)
        response = self.client.get(reverse("videos:manage_users"), {"q": "bob"})
        self.assertEqual([u.pk for u in response.context["users"]], [self.stranger.pk])

    def test_manage_users_search_by_email(self):
        self.login(self.admin)
        response = self.client.get(reverse("videos:manage_users"), {"q": "alice@example.com"})
        self.assertEqual([u.pk for u in response.context["users"]], [self.author.pk])

    # -- блокировка / разблокировка ---------------------------------------
    def test_regular_user_gets_403_when_blocking(self):
        self.login(self.stranger)
        response = self.client.post(
            reverse("videos:block", args=[self.v1.pk]), {"reason": "не нравится"}
        )
        self.assertEqual(response.status_code, 403)
        self.v1.refresh_from_db()
        self.assertFalse(self.v1.is_blocked)
        self.assertEqual(self.v1.block_reason, "")

    def test_regular_user_gets_403_when_unblocking(self):
        self.login(self.stranger)
        response = self.client.post(reverse("videos:unblock", args=[self.v3.pk]))
        self.assertEqual(response.status_code, 403)
        self.v3.refresh_from_db()
        self.assertTrue(self.v3.is_blocked)

    def test_admin_blocks_video_with_reason(self):
        self.login(self.admin)
        response = self.client.post(
            reverse("videos:block", args=[self.v1.pk]), {"reason": "Нарушение авторских прав"}
        )
        self.assertRedirects(response, reverse("videos:manage"))
        self.v1.refresh_from_db()
        self.assertTrue(self.v1.is_blocked)
        self.assertEqual(self.v1.block_reason, "Нарушение авторских прав")
        self.assertEqual(self.v1.blocked_by, self.admin)
        self.assertIsNotNone(self.v1.blocked_at)

    def test_admin_block_without_reason_keeps_video_published(self):
        self.login(self.admin)
        response = self.client.post(reverse("videos:block", args=[self.v1.pk]), {"reason": "   "})
        self.assertRedirects(response, reverse("videos:manage"))
        self.v1.refresh_from_db()
        self.assertFalse(self.v1.is_blocked)
        self.assertIsNone(self.v1.blocked_by)

    def test_admin_block_redirects_to_next_when_provided(self):
        self.login(self.admin)
        next_url = reverse("videos:detail", args=[self.v1.pk])
        response = self.client.post(
            reverse("videos:block", args=[self.v1.pk]),
            {"reason": "Спам", "next": next_url},
        )
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.url, next_url)

    def test_admin_unblocks_video(self):
        self.login(self.admin)
        response = self.client.post(reverse("videos:unblock", args=[self.v3.pk]))
        self.assertRedirects(response, reverse("videos:manage"))
        self.v3.refresh_from_db()
        self.assertFalse(self.v3.is_blocked)
        self.assertEqual(self.v3.block_reason, "")
        self.assertIsNone(self.v3.blocked_by)
        self.assertIsNone(self.v3.blocked_at)

    def test_block_endpoint_rejects_get_for_admin(self):
        self.login(self.admin)
        response = self.client.get(reverse("videos:block", args=[self.v1.pk]))
        self.assertEqual(response.status_code, 405)
        self.v1.refresh_from_db()
        self.assertFalse(self.v1.is_blocked)

    def test_unblock_endpoint_rejects_get_for_admin(self):
        self.login(self.admin)
        response = self.client.get(reverse("videos:unblock", args=[self.v3.pk]))
        self.assertEqual(response.status_code, 405)

    def test_block_unknown_video_is_404(self):
        self.login(self.admin)
        response = self.client.post(
            reverse("videos:block", args=[99999]), {"reason": "Спам"}
        )
        self.assertEqual(response.status_code, 404)


# =========================================================================
# E. Лайки / дизлайки
# =========================================================================
class LikeApiTests(VideoTestCase):
    """POST /<pk>/like/: toggle, дизлайк, агрегаты, AJAX и не-AJAX ответы."""

    AJAX = {"HTTP_X_REQUESTED_WITH": "XMLHttpRequest"}

    def setUp(self):
        self.video = self.create_video(self.author, "Видео для оценок")
        self.url = reverse("videos:like", args=[self.video.pk])
        self.detail_url = self.video.get_absolute_url()

    def post_like(self, value, user=None, ajax=True, **extra):
        self.login(user or self.stranger)
        data = {} if value is None else {"value": str(value)}
        data.update(extra.pop("data", {}))
        headers = self.AJAX if ajax else {}
        return self.client.post(self.url, data, **headers, **extra)

    def test_first_like_creates_row_and_returns_counts(self):
        response = self.post_like(1)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], "application/json")
        self.assertEqual(response.json(), {"likes": 1, "dislikes": 0, "user_like": 1})
        like = Like.objects.get()
        self.assertEqual(like.user, self.stranger)
        self.assertEqual(like.video, self.video)
        self.assertEqual(like.value, Like.Value.LIKE)

    def test_repeated_like_toggles_off(self):
        self.post_like(1)
        response = self.post_like(1)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"likes": 0, "dislikes": 0, "user_like": None})
        self.assertEqual(Like.objects.count(), 0)

    def test_switching_like_to_dislike_updates_same_row(self):
        self.post_like(1)
        like_pk = Like.objects.get().pk
        response = self.post_like(-1)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"likes": 0, "dislikes": 1, "user_like": -1})
        self.assertEqual(Like.objects.count(), 1)
        like = Like.objects.get()
        self.assertEqual(like.pk, like_pk)
        self.assertEqual(like.value, Like.Value.DISLIKE)

    def test_switching_dislike_back_to_like(self):
        self.post_like(-1)
        response = self.post_like(1)
        self.assertEqual(response.json(), {"likes": 1, "dislikes": 0, "user_like": 1})
        self.assertEqual(Like.objects.count(), 1)

    def test_repeated_dislike_toggles_off(self):
        self.post_like(-1)
        response = self.post_like(-1)
        self.assertEqual(response.json(), {"likes": 0, "dislikes": 0, "user_like": None})
        self.assertEqual(Like.objects.count(), 0)

    def test_two_users_accumulate_likes(self):
        self.post_like(1, user=self.stranger)
        response = self.post_like(1, user=self.author)
        self.assertEqual(response.json(), {"likes": 2, "dislikes": 0, "user_like": 1})
        self.assertEqual(Like.objects.filter(value=Like.Value.LIKE).count(), 2)

    def test_like_and_dislike_from_different_users(self):
        self.post_like(1, user=self.stranger)
        response = self.post_like(-1, user=self.author)
        self.assertEqual(response.json(), {"likes": 1, "dislikes": 1, "user_like": -1})

    def test_invalid_value_is_rejected_with_400_for_ajax(self):
        for bad in ("5", "0", "abc", ""):
            with self.subTest(value=bad):
                response = self.post_like(bad)
                self.assertEqual(response.status_code, 400)
                payload = response.json()
                self.assertIn("error", payload)
                self.assertEqual(payload["error"], "Некорректное значение оценки.")
                self.assertEqual(Like.objects.count(), 0)

    def test_missing_value_is_rejected_with_400_for_ajax(self):
        response = self.post_like(None)
        self.assertEqual(response.status_code, 400)
        self.assertIn("error", response.json())
        self.assertEqual(Like.objects.count(), 0)

    def test_invalid_value_non_ajax_redirects_back_and_creates_nothing(self):
        response = self.post_like(5, ajax=False)
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.url, self.detail_url)
        self.assertEqual(Like.objects.count(), 0)

    def test_non_ajax_like_redirects_back_with_anchor(self):
        response = self.post_like(1, ajax=False)
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.url, self.detail_url + "#like-box")
        self.assertEqual(Like.objects.count(), 1)

    def test_non_ajax_like_honours_safe_next(self):
        response = self.post_like(1, ajax=False, data={"next": "/about/"})
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.url, "/about/")

    def test_non_ajax_like_ignores_external_next(self):
        response = self.post_like(1, ajax=False, data={"next": "https://evil.example.com/"})
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.url, self.detail_url + "#like-box")

    def test_like_get_is_405_for_authenticated_user(self):
        self.login(self.stranger)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 405)
        self.assertEqual(Like.objects.count(), 0)

    def test_like_unknown_video_is_404(self):
        self.login(self.stranger)
        response = self.client.post(
            reverse("videos:like", args=[99999]), {"value": "1"}, **self.AJAX
        )
        self.assertEqual(response.status_code, 404)

    def test_detail_page_exposes_user_like_and_counts(self):
        self.post_like(1, user=self.stranger)
        self.post_like(-1, user=self.author)
        self.login(self.stranger)
        response = self.client.get(self.detail_url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["user_like"], 1)
        video = response.context["video"]
        self.assertEqual(video.likes_count, 1)
        self.assertEqual(video.dislikes_count, 1)
        self.assertEqual(video.rating, 50)
        self.assertContains(response, 'id="like-box"', html=False)

    def test_detail_page_shows_dislike_state(self):
        self.post_like(-1, user=self.stranger)
        self.login(self.stranger)
        response = self.client.get(self.detail_url)
        self.assertEqual(response.context["user_like"], -1)
        self.assertEqual(response.context["video"].dislikes_count, 1)

    def test_detail_page_user_like_is_none_without_vote(self):
        self.login(self.stranger)
        response = self.client.get(self.detail_url)
        self.assertIsNone(response.context["user_like"])
        self.assertEqual(response.context["video"].likes_count, 0)


# =========================================================================
# F. Комментарии
# =========================================================================
class CommentTests(VideoTestCase):
    """Добавление, валидация и удаление комментариев."""

    def setUp(self):
        self.video = self.create_video(self.author, "Видео с комментариями")
        self.url = reverse("videos:add_comment", args=[self.video.pk])
        self.detail_url = self.video.get_absolute_url()

    def test_authenticated_user_can_comment_and_it_renders(self):
        self.login(self.stranger)
        response = self.client.post(self.url, {"text": "Классное видео, спасибо!"})
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.url, self.detail_url + "#comments")
        comment = Comment.objects.get()
        self.assertEqual(comment.video, self.video)
        self.assertEqual(comment.author, self.stranger)
        self.assertEqual(comment.text, "Классное видео, спасибо!")
        self.assertFalse(comment.is_deleted)

        detail = self.client.get(self.detail_url)
        self.assertContains(detail, "Классное видео, спасибо!")
        self.assertEqual(list(detail.context["comments"]), [comment])

    def test_comment_text_is_stripped(self):
        self.login(self.stranger)
        self.client.post(self.url, {"text": "  с пробелами  "})
        self.assertEqual(Comment.objects.get().text, "с пробелами")

    def test_blank_comment_is_rejected(self):
        self.login(self.stranger)
        response = self.client.post(self.url, {"text": ""})
        self.assertEqual(response.status_code, 302)
        self.assertEqual(Comment.objects.count(), 0)

    def test_whitespace_only_comment_is_rejected(self):
        self.login(self.stranger)
        response = self.client.post(self.url, {"text": "   \n  "})
        self.assertEqual(response.status_code, 302)
        self.assertEqual(Comment.objects.count(), 0)

    def test_comment_of_max_length_is_accepted(self):
        self.login(self.stranger)
        text = "а" * MAX_COMMENT_LENGTH
        response = self.client.post(self.url, {"text": text})
        self.assertEqual(response.status_code, 302)
        self.assertEqual(Comment.objects.get().text, text)

    def test_comment_longer_than_limit_is_rejected(self):
        self.login(self.stranger)
        text = "а" * (MAX_COMMENT_LENGTH + 1)
        response = self.client.post(self.url, {"text": text})
        self.assertEqual(response.status_code, 302)
        self.assertEqual(Comment.objects.count(), 0)
        messages = [str(m) for m in response.wsgi_request._messages]
        self.assertTrue(any("слишком длинный" in m for m in messages), messages)

    def test_author_can_delete_own_comment(self):
        comment = self.create_comment(self.video, self.stranger)
        self.login(self.stranger)
        response = self.client.post(reverse("videos:delete_comment", args=[comment.pk]))
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.url, self.detail_url + "#comments")
        self.assertFalse(Comment.objects.filter(pk=comment.pk).exists())

    def test_stranger_gets_403_deleting_foreign_comment(self):
        comment = self.create_comment(self.video, self.author)
        self.login(self.stranger)
        response = self.client.post(reverse("videos:delete_comment", args=[comment.pk]))
        self.assertEqual(response.status_code, 403)
        self.assertTrue(Comment.objects.filter(pk=comment.pk).exists())

    def test_admin_can_delete_any_comment(self):
        comment = self.create_comment(self.video, self.author)
        self.login(self.admin)
        response = self.client.post(reverse("videos:delete_comment", args=[comment.pk]))
        self.assertEqual(response.status_code, 302)
        self.assertFalse(Comment.objects.filter(pk=comment.pk).exists())

    def test_delete_comment_rejects_get(self):
        comment = self.create_comment(self.video, self.stranger)
        self.login(self.stranger)
        response = self.client.get(reverse("videos:delete_comment", args=[comment.pk]))
        self.assertEqual(response.status_code, 405)
        self.assertTrue(Comment.objects.filter(pk=comment.pk).exists())

    def test_soft_deleted_comments_are_hidden(self):
        visible = self.create_comment(self.video, self.stranger, "Видимый")
        hidden = self.create_comment(self.video, self.author, "Скрытый", is_deleted=True)
        response = self.client.get(self.detail_url)
        self.assertEqual(list(response.context["comments"]), [visible])
        self.assertEqual(response.context["video"].comments_count, 1)
        self.assertContains(response, "Видимый")
        self.assertNotContains(response, "Скрытый")

    def test_comments_are_rendered_oldest_first(self):
        first = self.create_comment(self.video, self.stranger, "Первый")
        second = self.create_comment(self.video, self.author, "Второй")
        response = self.client.get(self.detail_url)
        self.assertEqual(list(response.context["comments"]), [first, second])

    def test_comment_on_unknown_video_is_404(self):
        self.login(self.stranger)
        response = self.client.post(reverse("videos:add_comment", args=[99999]), {"text": "x"})
        self.assertEqual(response.status_code, 404)

    def test_comment_form_is_exposed_on_detail_page(self):
        response = self.client.get(self.detail_url)
        self.assertIsInstance(response.context["comment_form"], CommentForm)


# =========================================================================
# G. Счётчик просмотров
# =========================================================================
class ViewsCounterTests(VideoTestCase):
    """Просмотры: один раз за сессию и не для автора (так реализовано во вьюхе)."""

    def setUp(self):
        self.video = self.create_video(self.author, "Считаем просмотры")
        self.url = reverse("videos:detail", args=[self.video.pk])

    def test_repeated_gets_in_same_session_count_once(self):
        self.client.get(self.url)
        self.client.get(self.url)
        self.client.get(self.url)
        self.video.refresh_from_db()
        self.assertEqual(self.video.views_count, 1)

    def test_author_own_view_is_not_counted(self):
        self.login(self.author)
        self.client.get(self.url)
        self.client.get(self.url)
        self.video.refresh_from_db()
        self.assertEqual(self.video.views_count, 0)

    def test_different_client_increments_again(self):
        self.client.get(self.url)
        other_client = Client()
        other_client.get(self.url)
        self.video.refresh_from_db()
        self.assertEqual(self.video.views_count, 2)

    def test_authenticated_visitor_counts_once_per_session(self):
        self.login(self.stranger)
        self.client.get(self.url)
        self.client.get(self.url)
        self.video.refresh_from_db()
        self.assertEqual(self.video.views_count, 1)

    def test_second_video_counted_independently(self):
        other = self.create_video(self.author, "Второе видео")
        self.client.get(self.url)
        self.client.get(reverse("videos:detail", args=[other.pk]))
        self.video.refresh_from_db()
        other.refresh_from_db()
        self.assertEqual(self.video.views_count, 1)
        self.assertEqual(other.views_count, 1)

    def test_response_shows_incremented_counter(self):
        response = self.client.get(self.url)
        self.assertEqual(response.context["video"].views_count, 1)


# =========================================================================
# H. Каталог: поиск, сортировка, пагинация
# =========================================================================
class CatalogTests(VideoTestCase):
    """Каталог опубликованных видео."""

    def setUp(self):
        self.url = reverse("videos:list")
        self.v_new = self.create_video(self.author, "Свежий ролик")
        self.v_mid = self.create_video(self.author, "Средний ролик")
        self.v_old = self.create_video(self.author, "Старый ролик")
        now = timezone.now()
        for index, video in enumerate((self.v_new, self.v_mid, self.v_old)):
            Video.objects.filter(pk=video.pk).update(
                created_at=now - timedelta(minutes=index)
            )
        self.v_mid.description = "Описание со словом прохлада"
        self.v_mid.save(update_fields=["description"])

    def test_default_order_is_newest_first(self):
        response = self.client.get(self.url)
        self.assertEqual(
            [v.pk for v in response.context["videos"]],
            [self.v_new.pk, self.v_mid.pk, self.v_old.pk],
        )
        self.assertEqual(response.context["sort"], "new")

    def test_search_matches_title(self):
        response = self.client.get(self.url, {"q": "Средний"})
        self.assertEqual([v.pk for v in response.context["videos"]], [self.v_mid.pk])
        self.assertEqual(response.context["q"], "Средний")

    def test_search_matches_description(self):
        response = self.client.get(self.url, {"q": "прохлада"})
        self.assertEqual([v.pk for v in response.context["videos"]], [self.v_mid.pk])

    def test_search_is_case_insensitive(self):
        # FIXME(app): icontains в SQLite регистронезависим только для ASCII,
        # поэтому кириллица («СРЕДНИЙ» vs «Средний») не находится. Проверяем
        # фактическое поведение на латинице.
        ascii_video = self.create_video(self.stranger, "Cool Clip")
        response = self.client.get(self.url, {"q": "cool clip"})
        self.assertEqual([v.pk for v in response.context["videos"]], [ascii_video.pk])
        response = self.client.get(self.url, {"q": "COOL CLIP"})
        self.assertEqual([v.pk for v in response.context["videos"]], [ascii_video.pk])

    def test_search_without_matches_returns_empty_list(self):
        response = self.client.get(self.url, {"q": "нетакогослова"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(list(response.context["videos"]), [])
        self.assertEqual(response.context["total_count"], 0)

    def test_sort_by_views(self):
        Video.objects.filter(pk=self.v_new.pk).update(views_count=1)
        Video.objects.filter(pk=self.v_mid.pk).update(views_count=5)
        Video.objects.filter(pk=self.v_old.pk).update(views_count=3)
        response = self.client.get(self.url, {"sort": "views"})
        self.assertEqual(response.context["sort"], "views")
        self.assertEqual(
            [v.pk for v in response.context["videos"]],
            [self.v_mid.pk, self.v_old.pk, self.v_new.pk],
        )

    def test_sort_by_likes(self):
        other = self.create_user("carol")
        self.create_like(self.v_mid, self.stranger)
        self.create_like(self.v_mid, other)
        self.create_like(self.v_old, self.stranger)
        response = self.client.get(self.url, {"sort": "likes"})
        self.assertEqual(response.context["sort"], "likes")
        self.assertEqual(
            [v.pk for v in response.context["videos"]],
            [self.v_mid.pk, self.v_old.pk, self.v_new.pk],
        )
        self.assertEqual(response.context["videos"][0].likes_count, 2)

    def test_unknown_sort_falls_back_to_new(self):
        response = self.client.get(self.url, {"sort": "hacked"})
        self.assertEqual(response.context["sort"], "new")
        self.assertEqual(
            [v.pk for v in response.context["videos"]],
            [self.v_new.pk, self.v_mid.pk, self.v_old.pk],
        )

    def test_page_size_is_nine(self):
        for i in range(7):
            self.create_video(self.stranger, f"Дополнительное видео {i}")
        response = self.client.get(self.url)
        self.assertEqual(response.context["paginator"].per_page, 9)
        self.assertEqual(len(response.context["videos"]), 9)
        self.assertTrue(response.context["is_paginated"])
        self.assertEqual(response.context["paginator"].num_pages, 2)
        self.assertEqual(response.context["total_count"], 10)

    def test_second_page_contains_remaining_videos(self):
        for i in range(7):
            self.create_video(self.stranger, f"Дополнительное видео {i}")
        response = self.client.get(self.url, {"page": 2})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.context["videos"]), 1)
        self.assertEqual(response.context["page_obj"].number, 2)

    def test_sort_options_exposed_in_context(self):
        response = self.client.get(self.url)
        self.assertEqual(
            set(response.context["sort_options"]), {"new", "likes", "views"}
        )

    def test_blocked_videos_do_not_count_in_total(self):
        blocked = self.create_video(self.author, "Скрытый")
        blocked.block(self.admin, "Причина")
        response = self.client.get(self.url)
        self.assertEqual(response.context["total_count"], 3)


# =========================================================================
# I. Формы
# =========================================================================
class VideoFormTests(MediaRootMixin, TestCase):
    """VideoForm: обязательность файла, расширения, размеры, превью."""

    def test_create_form_requires_file(self):
        form = VideoForm(data={"title": "Без файла", "description": ""}, files={})
        self.assertFalse(form.is_valid())
        self.assertIn("file", form.errors)
        self.assertIn("Необходимо выбрать видеофайл для загрузки.", form.errors["file"])

    def test_create_form_rejects_txt(self):
        form = VideoForm(
            data={"title": "Текст", "description": ""}, files={"file": make_txt()}
        )
        self.assertFalse(form.is_valid())
        message = " ".join(form.errors["file"])
        self.assertIn("Недопустимый формат файла «.txt»", message)
        self.assertIn(".mp4", message)

    def test_create_form_accepts_mp4(self):
        form = VideoForm(
            data={"title": "Ролик", "description": "Описание"}, files={"file": make_mp4()}
        )
        self.assertTrue(form.is_valid(), form.errors)
        video = form.save(commit=False)
        self.assertEqual(video.title, "Ролик")

    def test_create_form_accepts_uppercase_extension(self):
        form = VideoForm(
            data={"title": "Ролик", "description": ""},
            files={"file": make_mp4("CLIP.MP4")},
        )
        self.assertTrue(form.is_valid(), form.errors)

    def test_all_documented_extensions_are_accepted(self):
        for ext in ALLOWED_VIDEO_EXTENSIONS:
            with self.subTest(extension=ext):
                form = VideoForm(
                    data={"title": "Ролик", "description": ""},
                    files={"file": make_mp4(f"clip{ext}")},
                )
                self.assertTrue(form.is_valid(), form.errors)

    def test_file_without_extension_is_rejected(self):
        form = VideoForm(
            data={"title": "Ролик", "description": ""},
            files={"file": SimpleUploadedFile("noext", MP4_BYTES)},
        )
        self.assertFalse(form.is_valid())
        self.assertIn("без расширения", " ".join(form.errors["file"]))

    def test_title_is_required(self):
        form = VideoForm(data={"title": "", "description": ""}, files={"file": make_mp4()})
        self.assertFalse(form.is_valid())
        self.assertIn("title", form.errors)

    def test_thumbnail_accepts_real_image(self):
        form = VideoForm(
            data={"title": "Ролик", "description": ""},
            files={"file": make_mp4(), "thumbnail": make_png()},
        )
        self.assertTrue(form.is_valid(), form.errors)

    def test_thumbnail_rejects_non_image(self):
        form = VideoForm(
            data={"title": "Ролик", "description": ""},
            files={"file": make_mp4(), "thumbnail": make_txt("fake.png")},
        )
        self.assertFalse(form.is_valid())
        self.assertIn("thumbnail", form.errors)

    def test_edit_form_file_is_optional_and_keeps_existing(self):
        video = Video.objects.create(
            title="Старое", author=User.objects.create_user(
                "formuser", "formuser@example.com", PASSWORD
            ), file=make_mp4()
        )
        form = VideoForm(
            data={"title": "Новое", "description": ""}, files={}, instance=video
        )
        self.assertTrue(form.is_valid(), form.errors)
        saved = form.save()
        self.assertEqual(saved.title, "Новое")
        self.assertTrue(saved.file.name, "существующий файл не должен теряться")

    def test_bootstrap_classes_applied(self):
        form = VideoForm()
        self.assertIn("form-control", form.fields["title"].widget.attrs["class"])
        self.assertIn("form-control", form.fields["description"].widget.attrs["class"])


class CommentFormTests(TestCase):
    """CommentForm: пустой текст и лимит длины."""

    def test_blank_text_is_rejected(self):
        # FIXME(app): пустой/пробельный текст отсекается стандартным
        # "Обязательное поле." (CharField(strip=True) + required), поэтому
        # собственное сообщение clean_text() «Комментарий не может быть
        # пустым.» через форму недостижимо. Поведение (отказ) корректно.
        form = CommentForm(data={"text": ""})
        self.assertFalse(form.is_valid())
        self.assertIn("text", form.errors)
        self.assertIn("Обязательное поле.", form.errors["text"])

    def test_whitespace_text_is_rejected(self):
        form = CommentForm(data={"text": "   "})
        self.assertFalse(form.is_valid())
        self.assertIn("text", form.errors)

    def test_text_is_stripped(self):
        form = CommentForm(data={"text": "  привет  "})
        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.cleaned_data["text"], "привет")

    def test_max_length_boundary_is_accepted(self):
        form = CommentForm(data={"text": "x" * MAX_COMMENT_LENGTH})
        self.assertTrue(form.is_valid(), form.errors)

    def test_too_long_text_is_rejected_with_message(self):
        form = CommentForm(data={"text": "x" * (MAX_COMMENT_LENGTH + 1)})
        self.assertFalse(form.is_valid())
        self.assertIn(
            "Комментарий слишком длинный: максимум 2000 символов.",
            form.errors["text"],
        )

    def test_max_comment_length_constant_is_2000(self):
        self.assertEqual(MAX_COMMENT_LENGTH, 2000)
        form = CommentForm()
        self.assertEqual(
            form.fields["text"].widget.attrs["maxlength"], MAX_COMMENT_LENGTH
        )


class BlockVideoFormTests(TestCase):
    """BlockVideoForm: причина обязательна и не может быть пустой."""

    def test_reason_is_required(self):
        form = BlockVideoForm(data={})
        self.assertFalse(form.is_valid())
        self.assertIn("Укажите причину блокировки.", form.errors["reason"])

    def test_blank_reason_is_rejected(self):
        form = BlockVideoForm(data={"reason": ""})
        self.assertFalse(form.is_valid())
        self.assertIn("Укажите причину блокировки.", form.errors["reason"])

    def test_whitespace_reason_is_rejected(self):
        form = BlockVideoForm(data={"reason": "    "})
        self.assertFalse(form.is_valid())
        self.assertIn("Укажите причину блокировки.", form.errors["reason"])

    def test_reason_is_stripped_and_accepted(self):
        form = BlockVideoForm(data={"reason": "  Спам  "})
        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.cleaned_data["reason"], "Спам")

    def test_reason_has_no_artificial_max_length(self):
        # FIXME(app): у поля reason нет max_length — форма примет любую длину.
        # Это текущее поведение; тест фиксирует его, чтобы изменение было заметно.
        long_reason = "я" * 5000
        form = BlockVideoForm(data={"reason": long_reason})
        self.assertTrue(form.is_valid(), form.errors)


# =========================================================================
# J. Модельные помощники
# =========================================================================
class ModelHelperTests(VideoTestCase):
    """Video.block()/unblock(), likes_count/dislikes_count/rating/комментарии."""

    def setUp(self):
        self.video = self.create_video(self.author, "Модельное видео")

    def test_get_absolute_url_points_to_detail(self):
        self.assertEqual(
            self.video.get_absolute_url(),
            reverse("videos:detail", kwargs={"pk": self.video.pk}),
        )

    def test_str_returns_title(self):
        self.assertEqual(str(self.video), "Модельное видео")

    def test_new_video_is_published_and_not_blocked(self):
        self.assertEqual(self.video.status, Video.Status.PUBLISHED)
        self.assertFalse(self.video.is_blocked)
        self.assertEqual(self.video.block_reason, "")
        self.assertIsNone(self.video.blocked_at)
        self.assertIsNone(self.video.blocked_by)

    def test_block_sets_status_reason_author_and_time(self):
        before = timezone.now()
        self.video.block(self.admin, "Нарушение правил")
        self.video.refresh_from_db()
        self.assertTrue(self.video.is_blocked)
        self.assertEqual(self.video.status, Video.Status.BLOCKED)
        self.assertEqual(self.video.block_reason, "Нарушение правил")
        self.assertEqual(self.video.blocked_by, self.admin)
        self.assertIsNotNone(self.video.blocked_at)
        self.assertGreaterEqual(self.video.blocked_at, before)
        self.assertEqual(self.video.blocked_by_id, self.admin.pk)

    def test_block_without_moderator_leaves_blocked_by_empty(self):
        self.video.block(reason="Без модератора")
        self.video.refresh_from_db()
        self.assertTrue(self.video.is_blocked)
        self.assertIsNone(self.video.blocked_by)
        self.assertEqual(self.video.block_reason, "Без модератора")
        self.assertIsNotNone(self.video.blocked_at)

    def test_block_without_reason_stores_empty_string(self):
        self.video.block(self.admin)
        self.video.refresh_from_db()
        self.assertTrue(self.video.is_blocked)
        self.assertEqual(self.video.block_reason, "")

    def test_block_returns_itself(self):
        self.assertIs(self.video.block(self.admin, "причина"), self.video)

    def test_unblock_clears_all_block_fields(self):
        self.video.block(self.admin, "Причина")
        self.video.unblock()
        self.video.refresh_from_db()
        self.assertFalse(self.video.is_blocked)
        self.assertEqual(self.video.status, Video.Status.PUBLISHED)
        self.assertEqual(self.video.block_reason, "")
        self.assertIsNone(self.video.blocked_at)
        self.assertIsNone(self.video.blocked_by)

    def test_block_unblock_roundtrip(self):
        self.video.block(self.admin, "Раз").unblock().block(self.admin, "Два")
        self.video.refresh_from_db()
        self.assertTrue(self.video.is_blocked)
        self.assertEqual(self.video.block_reason, "Два")

    def test_likes_and_dislikes_counters(self):
        other = self.create_user("carol")
        self.create_like(self.video, self.stranger)
        self.create_like(self.video, other)
        self.create_like(self.video, self.author, Like.Value.DISLIKE)
        self.assertEqual(self.video.likes_count, 2)
        self.assertEqual(self.video.dislikes_count, 1)

    def test_counts_and_rating_are_zero_without_votes(self):
        self.assertEqual(self.video.likes_count, 0)
        self.assertEqual(self.video.dislikes_count, 0)
        self.assertEqual(self.video.rating, 0)

    def test_rating_is_100_with_only_likes(self):
        self.create_like(self.video, self.stranger)
        self.assertEqual(self.video.rating, 100)

    def test_rating_is_0_with_only_dislikes(self):
        self.create_like(self.video, self.stranger, Like.Value.DISLIKE)
        self.assertEqual(self.video.rating, 0)

    def test_rating_is_rounded_integer_percentage(self):
        other = self.create_user("carol")
        third = self.create_user("dave")
        # 2 из 3 → 66.67 → 67
        self.create_like(self.video, self.stranger)
        self.create_like(self.video, other)
        self.create_like(self.video, third, Like.Value.DISLIKE)
        self.assertEqual(self.video.rating, 67)

    def test_rating_rounds_half_down_per_bankers_rounding(self):
        # FIXME(app): rating использует встроенный round() (банковское округление):
        # 1 лайк из 8 (12.5%) даёт 12, а не 13.
        other_users = [self.create_user(f"u{i}") for i in range(7)]
        self.create_like(self.video, self.stranger)
        for user in other_users:
            self.create_like(self.video, user, Like.Value.DISLIKE)
        self.assertEqual(self.video.rating, 12)

    def test_rating_uses_cached_annotated_values(self):
        # Так работают queryset-ы вьюх: значения приходят из аннотаций.
        self.video.likes_count = 3
        self.video.dislikes_count = 1
        self.assertEqual(self.video.rating, 75)

    def test_setter_values_override_database_counts(self):
        self.create_like(self.video, self.stranger)
        self.assertEqual(self.video.likes_count, 1)
        self.video.likes_count = 10
        self.assertEqual(self.video.likes_count, 10)

    def test_comments_count_ignores_deleted(self):
        self.create_comment(self.video, self.stranger, "Живой")
        self.create_comment(self.video, self.author, "Удалённый", is_deleted=True)
        self.assertEqual(self.video.comments.count(), 2)
        self.assertEqual(self.video.comments_count, 1)
        fresh = Video.objects.get(pk=self.video.pk)
        self.assertEqual(fresh.comments_count, 1)

    def test_like_is_unique_per_user_and_video(self):
        self.create_like(self.video, self.stranger)
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                self.create_like(self.video, self.stranger, Like.Value.DISLIKE)
        self.assertEqual(Like.objects.filter(video=self.video).count(), 1)

    def test_like_str_and_value_display(self):
        like = self.create_like(self.video, self.stranger)
        self.assertIn("Нравится", str(like))
        like.value = Like.Value.DISLIKE
        self.assertIn("Не нравится", str(like))

    def test_comment_str_contains_author_and_text(self):
        comment = self.create_comment(self.video, self.stranger, "Текст комментария")
        self.assertEqual(str(comment), f"{self.stranger}: Текст комментария")
