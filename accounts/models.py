from django.contrib.auth.models import AbstractUser
from django.db import models


class User(AbstractUser):
    """Кастомная модель пользователя с ролью и биографией."""

    class Role(models.TextChoices):
        USER = "user", "Пользователь"
        ADMIN = "admin", "Администратор"

    role = models.CharField(
        "Роль",
        max_length=20,
        choices=Role.choices,
        default=Role.USER,
    )
    bio = models.TextField("О себе", blank=True)

    class Meta:
        verbose_name = "Пользователь"
        verbose_name_plural = "Пользователи"
        ordering = ["-date_joined"]

    def __str__(self):
        return self.username

    @property
    def is_admin_role(self) -> bool:
        """True, если пользователь — администратор по роли или по флагам staff/superuser."""
        return self.role == "admin" or self.is_superuser or self.is_staff

    @property
    def display_role(self) -> str:
        """Человекочитаемая роль для отображения в интерфейсе."""
        if self.is_superuser or self.is_staff:
            return "Администратор"
        return self.get_role_display()
