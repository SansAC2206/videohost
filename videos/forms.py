import os

from django import forms
from django.core.exceptions import ValidationError
from PIL import Image

from .models import Comment, Video

# Допустимые расширения видеофайлов
ALLOWED_VIDEO_EXTENSIONS = (
    ".mp4",
    ".webm",
    ".ogg",
    ".ogv",
    ".mov",
    ".m4v",
    ".avi",
    ".mkv",
)

MAX_VIDEO_SIZE = 500 * 1024 * 1024  # 500 МБ
MAX_THUMBNAIL_SIZE = 5 * 1024 * 1024  # 5 МБ
MAX_COMMENT_LENGTH = 2000


class BootstrapFormMixin:
    """Добавляет Bootstrap-классы всем полям формы."""

    def _apply_bootstrap(self):
        for field in self.fields.values():
            widget = field.widget
            css_class = widget.attrs.get("class", "")
            if isinstance(widget, (forms.CheckboxInput, forms.CheckboxSelectMultiple)):
                target = "form-check-input"
            elif isinstance(widget, forms.Select):
                target = "form-select"
            else:
                target = "form-control"
            if target not in css_class:
                widget.attrs["class"] = f"{css_class} {target}".strip()


class VideoForm(BootstrapFormMixin, forms.ModelForm):
    """Форма загрузки/редактирования видео."""

    class Meta:
        model = Video
        fields = ("title", "description", "file", "thumbnail")
        widgets = {
            "title": forms.TextInput(attrs={
                "placeholder": "Например: «Отпуск на море — 2025»",
                "maxlength": 200,
            }),
            "description": forms.Textarea(attrs={
                "rows": 4,
                "placeholder": "Расскажите, о чём это видео…",
            }),
            "file": forms.ClearableFileInput(attrs={
                "accept": ",".join(ALLOWED_VIDEO_EXTENSIONS),
            }),
            "thumbnail": forms.ClearableFileInput(attrs={
                "accept": "image/*",
            }),
        }
        labels = {
            "title": "Название",
            "description": "Описание",
            "file": "Видеофайл",
            "thumbnail": "Превью (обложка)",
        }
        help_texts = {
            "file": (
                "Допустимые форматы: MP4, WebM, OGG, MOV, M4V, AVI, MKV. "
                "Максимальный размер — 500 МБ."
            ),
            "thumbnail": "Изображение-обложка размером не более 5 МБ.",
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.instance and self.instance.pk:
            self.fields["file"].help_text = (
                "Оставьте поле пустым, чтобы сохранить текущий видеофайл. "
                "Допустимые форматы: MP4, WebM, OGG, MOV, M4V, AVI, MKV, до 500 МБ."
            )
        self._apply_bootstrap()

    def clean_file(self):
        file = self.cleaned_data.get("file")
        is_create = not (self.instance and self.instance.pk)

        if not file:
            if is_create:
                raise ValidationError("Необходимо выбрать видеофайл для загрузки.")
            return file

        # Если при редактировании вернулся уже сохранённый файл — не проверяем его повторно.
        if not is_create and getattr(file, "_committed", False):
            return file

        name = getattr(file, "name", "") or ""
        extension = os.path.splitext(name)[1].lower()
        if extension not in ALLOWED_VIDEO_EXTENSIONS:
            raise ValidationError(
                "Недопустимый формат файла «%(ext)s». Разрешены: %(allowed)s.",
                params={
                    "ext": extension or "без расширения",
                    "allowed": ", ".join(ALLOWED_VIDEO_EXTENSIONS),
                },
            )

        size = getattr(file, "size", None)
        if size is not None and size > MAX_VIDEO_SIZE:
            raise ValidationError(
                "Размер файла превышает 500 МБ (загружено %(size).1f МБ).",
                params={"size": size / (1024 * 1024)},
            )
        return file

    def clean_thumbnail(self):
        thumbnail = self.cleaned_data.get("thumbnail")
        if not thumbnail:
            return thumbnail
        if getattr(thumbnail, "_committed", False):
            return thumbnail

        size = getattr(thumbnail, "size", None)
        if size is not None and size > MAX_THUMBNAIL_SIZE:
            raise ValidationError(
                "Размер изображения не должен превышать 5 МБ (загружено %(size).1f МБ).",
                params={"size": size / (1024 * 1024)},
            )

        try:
            with Image.open(thumbnail) as image:
                image.verify()
        except Exception:
            raise ValidationError("Файл не является изображением. Загрузите JPG, PNG или WebP.")
        finally:
            try:
                thumbnail.seek(0)
            except Exception:
                pass
        return thumbnail


class CommentForm(BootstrapFormMixin, forms.ModelForm):
    """Форма добавления комментария."""

    class Meta:
        model = Comment
        fields = ("text",)
        widgets = {
            "text": forms.Textarea(attrs={
                "rows": 2,
                "placeholder": "Ваш комментарий…",
                "maxlength": MAX_COMMENT_LENGTH,
            }),
        }
        labels = {"text": "Комментарий"}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._apply_bootstrap()

    def clean_text(self):
        text = (self.cleaned_data.get("text") or "").strip()
        if not text:
            raise ValidationError("Комментарий не может быть пустым.")
        if len(text) > MAX_COMMENT_LENGTH:
            raise ValidationError(
                "Комментарий слишком длинный: максимум %(limit)d символов.",
                params={"limit": MAX_COMMENT_LENGTH},
            )
        return text


class BlockVideoForm(BootstrapFormMixin, forms.Form):
    """Форма блокировки видео администратором."""

    reason = forms.CharField(
        label="Причина блокировки",
        required=True,
        widget=forms.Textarea(attrs={
            "rows": 3,
            "placeholder": "Опишите, какое правило нарушает видео…",
        }),
        error_messages={"required": "Укажите причину блокировки."},
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._apply_bootstrap()

    def clean_reason(self):
        reason = (self.cleaned_data.get("reason") or "").strip()
        if not reason:
            raise ValidationError("Укажите причину блокировки.")
        return reason
