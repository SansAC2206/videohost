from functools import wraps

from django.conf import settings
from django.contrib.auth.views import redirect_to_login
from django.core.exceptions import PermissionDenied
from django.contrib.auth.mixins import LoginRequiredMixin, UserPassesTestMixin


# ----------------------------------------------------------------------
# Декораторы для функциональных представлений
# ----------------------------------------------------------------------
def admin_required(view_func):
    """Доступ только администраторам.

    Анонимный пользователь получает redirect на LOGIN_URL с параметром next,
    авторизованный не-администратор — 403 (PermissionDenied).
    """

    @wraps(view_func)
    def _wrapped(request, *args, **kwargs):
        if not request.user.is_authenticated:
            return redirect_to_login(request.get_full_path(), settings.LOGIN_URL)
        if not request.user.is_admin_role:
            raise PermissionDenied("Доступ к этому разделу разрешён только администраторам.")
        return view_func(request, *args, **kwargs)

    return _wrapped


def author_or_admin_required(view_func):
    """Декоратор для функциональных представлений: автор объекта или админ.

    Объект должен передаваться в представление (obj или его автор проверяются
    по атрибуту ``author`` / ``author_id``).
    """

    @wraps(view_func)
    def _wrapped(request, *args, **kwargs):
        if not request.user.is_authenticated:
            return redirect_to_login(request.get_full_path(), settings.LOGIN_URL)
        obj = kwargs.get("obj")
        if obj is not None:
            if not (request.user.is_admin_role or obj.author_id == request.user.pk):
                raise PermissionDenied("Действие доступно только автору или администратору.")
        return view_func(request, *args, **kwargs)

    return _wrapped


# ----------------------------------------------------------------------
# Миксины для class-based представлений
# ----------------------------------------------------------------------
class AdminRequiredMixin(LoginRequiredMixin):
    """Миксин: анонимный пользователь → redirect на логин, не-админ → 403."""

    raise_exception = False

    def dispatch(self, request, *args, **kwargs):
        if request.user.is_authenticated and not request.user.is_admin_role:
            raise PermissionDenied("Доступ к этому разделу разрешён только администраторам.")
        # Для анонимных пользователей сработает LoginRequiredMixin (redirect с next).
        return super().dispatch(request, *args, **kwargs)


class AuthorOrAdminMixin(UserPassesTestMixin):
    """Миксин: доступ к редактированию/удалению только автору или админу."""

    def test_func(self):
        user = self.request.user
        if not user.is_authenticated:
            return False
        obj = self.get_object()
        return user.is_admin_role or getattr(obj, "author_id", None) == user.pk

    def handle_no_permission(self):
        if not self.request.user.is_authenticated:
            return super().handle_no_permission()
        raise PermissionDenied("Действие доступно только автору видео или администратору.")
