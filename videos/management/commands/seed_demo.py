"""Идемпотентное наполнение базы демонстрационными данными (без обращения к сети)."""

from datetime import timedelta

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from videos.models import Comment, Like, Video

User = get_user_model()

BLOCK_REASON = "Нарушение правил сообщества"

USERS = [
    {
        "username": "admin",
        "password": "admin12345",
        "email": "admin@example.com",
        "role": "admin",
        "is_staff": True,
        "is_superuser": True,
        "bio": "Администратор сервиса VideoHost.",
    },
    {
        "username": "alice",
        "password": "alice12345",
        "email": "alice@example.com",
        "role": "user",
        "is_staff": False,
        "is_superuser": False,
        "bio": "Люблю снимать путешествия и обзоры.",
    },
    {
        "username": "bob",
        "password": "bob12345",
        "email": "bob@example.com",
        "role": "user",
        "is_staff": False,
        "is_superuser": False,
        "bio": "Монтирую короткие ролики и обучающие видео.",
    },
]

# (title, description, author_username, views_count, status, days_ago)
VIDEOS = [
    ("Отпуск на море — 2025", "Тёплое море, закаты и немного романтики. Полная версия поездки на юг.", "alice", 132, "published", 1),
    ("Обзор нового смартфона", "Подробный обзор флагмана: экран, камера, автономность и выводы.", "bob", 87, "published", 2),
    ("Готовим пасту за 15 минут", "Простой рецепт домашней пасты с томатами и базиликом.", "alice", 45, "published", 3),
    ("Утренняя зарядка для начинающих", "Комплекс лёгких упражнений на 10 минут для бодрого старта дня.", "bob", 210, "published", 4),
    ("Прогулка по вечернему городу", "Городские огни, набережная и неспешная прогулка с камерой.", "alice", 28, "published", 5),
    ("Как настроить рабочее место", "Собираем эргономичное рабочее место для продуктивной работы дома.", "bob", 63, "published", 6),
    ("Заброшенный завод: исследование", "Исследуем заброшенное промышленное здание (содержит опасные трюки).", "alice", 15, "blocked", 7),
    ("Мой первый влог", "Знакомство с каналом: кто я и о чём будут следующие видео.", "bob", 5, "published", 8),
]

# (video_title, username, value)
LIKES = [
    ("Отпуск на море — 2025", "bob", 1),
    ("Отпуск на море — 2025", "admin", 1),
    ("Отпуск на море — 2025", "alice", 1),
    ("Обзор нового смартфона", "alice", 1),
    ("Обзор нового смартфона", "admin", -1),
    ("Готовим пасту за 15 минут", "bob", 1),
    ("Готовим пасту за 15 минут", "admin", 1),
    ("Утренняя зарядка для начинающих", "alice", 1),
    ("Утренняя зарядка для начинающих", "admin", 1),
    ("Прогулка по вечернему городу", "bob", -1),
    ("Как настроить рабочее место", "alice", 1),
    ("Как настроить рабочее место", "admin", 1),
    ("Заброшенный завод: исследование", "bob", -1),
    ("Мой первый влог", "alice", 1),
]

# (video_title, username, text)
COMMENTS = [
    ("Отпуск на море — 2025", "bob", "Шикарные виды! Особенно закат на 2:15."),
    ("Отпуск на море — 2025", "admin", "Отличный ролик, спасибо за позитив."),
    ("Обзор нового смартфона", "alice", "Аккуратный обзор, но не хватает теста камеры в темноте."),
    ("Готовим пасту за 15 минут", "bob", "Приготовил по рецепту — получилось вкусно!"),
    ("Утренняя зарядка для начинающих", "alice", "Делаю каждое утро, заряжает бодростью."),
    ("Прогулка по вечернему городу", "admin", "Атмосферно. Хорошая музыка на фоне."),
    ("Как настроить рабочее место", "alice", "Полезные советы по освещению."),
    ("Заброшенный завод: исследование", "bob", "Жаль, но правила есть правила."),
]


class Command(BaseCommand):
    help = "Создаёт демонстрационных пользователей, видео, лайки и комментарии (идемпотентно)."

    @transaction.atomic
    def handle(self, *args, **options):
        users = {}
        for data in USERS:
            user, created = User.objects.get_or_create(
                username=data["username"],
                defaults={
                    "email": data["email"],
                    "role": data["role"],
                    "is_staff": data["is_staff"],
                    "is_superuser": data["is_superuser"],
                    "bio": data["bio"],
                },
            )
            # Гарантируем корректные роль/флаги/email даже для существующих записей.
            changed = False
            for field in ("email", "role", "is_staff", "is_superuser", "bio"):
                if getattr(user, field) != data[field]:
                    setattr(user, field, data[field])
                    changed = True
            if created or not user.check_password(data["password"]):
                user.set_password(data["password"])
                changed = True
            if changed:
                user.save()
            users[data["username"]] = user
            if created:
                self.stdout.write(self.style.SUCCESS(f"  + пользователь {user.username}"))
            else:
                self.stdout.write(f"  = пользователь {user.username} (уже существует)")

        admin_user = users["admin"]
        now = timezone.now()

        videos = {}
        for title, description, author_username, views, status, days_ago in VIDEOS:
            video, created = Video.objects.get_or_create(
                title=title,
                defaults={
                    "description": description,
                    "author": users[author_username],
                    "views_count": views,
                },
            )
            # Синхронизируем демо-поля (кроме статуса — им управляет блокировка).
            Video.objects.filter(pk=video.pk).update(
                description=description,
                author=users[author_username],
                views_count=views,
                created_at=now - timedelta(days=days_ago),
            )
            video.refresh_from_db()
            if status == Video.Status.BLOCKED and not video.is_blocked:
                video.block(admin_user, BLOCK_REASON)
            elif status == Video.Status.PUBLISHED and video.is_blocked:
                video.unblock()
            videos[title] = video
            self.stdout.write(
                ("  + " if created else "  = ") + f"видео «{title}» ({video.get_status_display()})"
            )

        likes_created = 0
        for title, username, value in LIKES:
            _, created = Like.objects.update_or_create(
                user=users[username],
                video=videos[title],
                defaults={"value": value},
            )
            likes_created += int(created)

        comments_created = 0
        for title, username, text in COMMENTS:
            _, created = Comment.objects.get_or_create(
                video=videos[title],
                author=users[username],
                text=text,
            )
            comments_created += int(created)

        # Итоговая сводка
        published = Video.objects.filter(status=Video.Status.PUBLISHED).count()
        blocked = Video.objects.filter(status=Video.Status.BLOCKED).count()
        self.stdout.write("")
        self.stdout.write(self.style.MIGRATE_HEADING("Сводка seed_demo:"))
        self.stdout.write(f"  Пользователей: {User.objects.count()} (создано/обновлено: {len(USERS)})")
        self.stdout.write(
            f"  Видео: {Video.objects.count()} (опубликовано: {published}, заблокировано: {blocked})"
        )
        self.stdout.write(f"  Лайков/дизлайков: {Like.objects.count()} (новых: {likes_created})")
        self.stdout.write(
            f"  Комментариев: {Comment.objects.count()} (новых: {comments_created})"
        )
        self.stdout.write("  Учётные записи: admin/admin12345, alice/alice12345, bob/bob12345")
        self.stdout.write(self.style.SUCCESS("Демо-данные готовы."))
