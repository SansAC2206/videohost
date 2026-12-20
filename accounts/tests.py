"""Тесты приложения accounts: регистрация, вход/выход и роли пользователей."""

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

User = get_user_model()

PASSWORD = "Sup3rSecretPass42"


class RegistrationTests(TestCase):
    """Регистрация нового пользователя."""

    def setUp(self):
        self.url = reverse("accounts:register")

    def test_page_renders(self):
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "accounts/register.html")
        self.assertIn("form", response.context)

    def test_registration_creates_user_with_user_role_and_logs_in(self):
        response = self.client.post(self.url, {
            "username": "newbie",
            "email": "NewBie@Example.COM",
            "password1": PASSWORD,
            "password2": PASSWORD,
        })
        self.assertRedirects(response, reverse("videos:list"))
        user = User.objects.get(username="newbie")
        self.assertEqual(user.email, "newbie@example.com")
        self.assertEqual(user.role, User.Role.USER)
        self.assertFalse(user.is_admin_role)
        self.assertEqual(int(self.client.session["_auth_user_id"]), user.pk)

    def test_duplicate_email_is_rejected_case_insensitively(self):
        User.objects.create_user("first", "dup@example.com", PASSWORD)
        response = self.client.post(self.url, {
            "username": "second",
            "email": "DUP@example.com",
            "password1": PASSWORD,
            "password2": PASSWORD,
        })
        self.assertEqual(response.status_code, 200)
        self.assertFalse(User.objects.filter(username="second").exists())
        self.assertIn("email", response.context["form"].errors)

    def test_weak_password_is_rejected(self):
        response = self.client.post(self.url, {
            "username": "weakling",
            "email": "weak@example.com",
            "password1": "12345678",
            "password2": "12345678",
        })
        self.assertEqual(response.status_code, 200)
        self.assertFalse(User.objects.filter(username="weakling").exists())
        self.assertTrue(response.context["form"].errors)

    def test_authenticated_user_is_redirected_away(self):
        User.objects.create_user("known", "known@example.com", PASSWORD)
        self.client.login(username="known", password=PASSWORD)
        response = self.client.get(self.url)
        self.assertRedirects(response, reverse("videos:list"))


class LoginLogoutTests(TestCase):
    """Авторизация и выход из учётной записи."""

    def setUp(self):
        self.user = User.objects.create_user("viewer", "viewer@example.com", PASSWORD)
        self.login_url = reverse("accounts:login")
        self.logout_url = reverse("accounts:logout")

    def test_login_page_renders(self):
        response = self.client.get(self.login_url)
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "accounts/login.html")

    def test_login_success_redirects_to_catalog(self):
        response = self.client.post(
            self.login_url, {"username": "viewer", "password": PASSWORD}
        )
        self.assertRedirects(response, reverse("videos:list"))
        self.assertEqual(int(self.client.session["_auth_user_id"]), self.user.pk)

    def test_login_honours_next_parameter(self):
        response = self.client.post(
            self.login_url + "?next=/my/",
            {"username": "viewer", "password": PASSWORD},
        )
        self.assertRedirects(response, "/my/")

    def test_login_with_wrong_password_fails(self):
        response = self.client.post(
            self.login_url, {"username": "viewer", "password": "wrong-pass-1"}
        )
        self.assertEqual(response.status_code, 200)
        self.assertNotIn("_auth_user_id", self.client.session)
        self.assertTrue(response.context["form"].errors)

    def test_logout_via_post(self):
        self.client.login(username="viewer", password=PASSWORD)
        response = self.client.post(self.logout_url)
        self.assertRedirects(response, reverse("videos:list"))
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_logout_via_get_is_not_allowed(self):
        self.client.login(username="viewer", password=PASSWORD)
        response = self.client.get(self.logout_url)
        self.assertEqual(response.status_code, 405)


class RoleTests(TestCase):
    """Роли: гость / пользователь / администратор."""

    def test_default_role_is_user(self):
        user = User.objects.create_user("plain", "plain@example.com", PASSWORD)
        self.assertEqual(user.role, User.Role.USER)
        self.assertFalse(user.is_admin_role)
        self.assertEqual(user.display_role, "Пользователь")

    def test_admin_role_flag(self):
        user = User.objects.create_user(
            "boss", "boss@example.com", PASSWORD, role=User.Role.ADMIN
        )
        self.assertTrue(user.is_admin_role)
        self.assertEqual(user.display_role, "Администратор")

    def test_superuser_is_admin_regardless_of_role(self):
        user = User.objects.create_superuser("root", "root@example.com", PASSWORD)
        self.assertTrue(user.is_admin_role)
        self.assertEqual(user.display_role, "Администратор")
