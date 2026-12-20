from django import forms
from django.contrib.auth.forms import AuthenticationForm, UserCreationForm

from .models import User


class BootstrapFormMixin:
    """Добавляет Bootstrap-класс form-control всем полям формы."""

    def _apply_bootstrap(self):
        for field in self.fields.values():
            css_class = field.widget.attrs.get("class", "")
            if "form-control" not in css_class:
                field.widget.attrs["class"] = f"{css_class} form-control".strip()


class RegisterForm(BootstrapFormMixin, UserCreationForm):
    """Форма регистрации нового пользователя."""

    email = forms.EmailField(
        label="Email",
        required=True,
        help_text="Укажите действующий адрес электронной почты — он должен быть уникальным.",
        widget=forms.EmailInput(attrs={
            "autocomplete": "email",
            "placeholder": "user@example.com",
            "class": "form-control",
        }),
    )

    class Meta:
        model = User
        fields = ("username", "email")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        self.fields["username"].label = "Имя пользователя"
        self.fields["username"].help_text = (
            "Обязательное поле. Не более 150 символов. Разрешены буквы, цифры и символы @/./+/-/_"
        )
        self.fields["username"].widget.attrs.update({
            "autocomplete": "username",
            "placeholder": "Введите имя пользователя",
            "autofocus": True,
        })

        self.fields["password1"].label = "Пароль"
        self.fields["password1"].help_text = (
            "Пароль должен содержать не менее 8 символов и не может быть слишком простым "
            "(например, состоять только из цифр)."
        )
        self.fields["password1"].widget.attrs.update({
            "autocomplete": "new-password",
            "placeholder": "Придумайте пароль",
        })

        self.fields["password2"].label = "Подтверждение пароля"
        self.fields["password2"].help_text = "Введите тот же пароль ещё раз для подтверждения."
        self.fields["password2"].widget.attrs.update({
            "autocomplete": "new-password",
            "placeholder": "Повторите пароль",
        })

        self._apply_bootstrap()

    def clean_email(self):
        email = self.cleaned_data["email"].strip().lower()
        if User.objects.filter(email__iexact=email).exists():
            raise forms.ValidationError(
                "Пользователь с таким адресом электронной почты уже зарегистрирован."
            )
        return email


class LoginForm(BootstrapFormMixin, AuthenticationForm):
    """Форма входа на сайт."""

    username = forms.CharField(
        label="Имя пользователя",
        widget=forms.TextInput(attrs={
            "autofocus": True,
            "autocomplete": "username",
            "placeholder": "Введите имя пользователя",
        }),
    )
    password = forms.CharField(
        label="Пароль",
        strip=False,
        widget=forms.PasswordInput(attrs={
            "autocomplete": "current-password",
            "placeholder": "Введите пароль",
        }),
    )

    error_messages = {
        "invalid_login": "Неверное имя пользователя или пароль. Проверьте введённые данные.",
        "inactive": "Эта учётная запись отключена.",
    }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._apply_bootstrap()
