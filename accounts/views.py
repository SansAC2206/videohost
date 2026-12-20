from django.contrib import messages
from django.contrib.auth import login
from django.contrib.auth.views import LoginView, LogoutView
from django.shortcuts import redirect, render

from .forms import LoginForm, RegisterForm


def register(request):
    """Регистрация нового пользователя с автоматическим входом."""
    if request.user.is_authenticated:
        return redirect("videos:list")

    if request.method == "POST":
        form = RegisterForm(request.POST)
        if form.is_valid():
            user = form.save()
            login(request, user)
            messages.success(
                request,
                f"Добро пожаловать, {user.username}! Регистрация прошла успешно.",
            )
            return redirect("videos:list")
        messages.error(request, "Не удалось создать аккаунт. Проверьте ошибки в форме.")
    else:
        form = RegisterForm()

    return render(request, "accounts/register.html", {"form": form})


class CustomLoginView(LoginView):
    """Вход пользователя с приветственным сообщением."""

    template_name = "accounts/login.html"
    authentication_form = LoginForm
    redirect_authenticated_user = True

    def form_valid(self, form):
        response = super().form_valid(form)
        messages.success(self.request, f"С возвращением, {self.request.user.username}!") 
        return response

    def form_invalid(self, form):
        messages.error(self.request, "Не удалось войти. Проверьте имя пользователя и пароль.")
        return super().form_invalid(form)


class CustomLogoutView(LogoutView):
    """Выход пользователя. Доступен только через POST-запрос."""

    # next_page не задаём — используется settings.LOGOUT_REDIRECT_URL ("videos:list")
    next_page = None
    http_method_names = ["post", "options"]

    def post(self, request, *args, **kwargs):
        response = super().post(request, *args, **kwargs)
        messages.info(request, "Вы вышли из учётной записи. До новых встреч!")
        return response
