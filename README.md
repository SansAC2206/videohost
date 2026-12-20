# VideoHost — учебный видеохостинг на Django

Учебный проект (курсовая работа): веб-сервис видеохостинга, в котором зарегистрированные
пользователи загружают видеоролики с обложкой, смотрят их, ставят лайки/дизлайки и пишут
комментарии, а администратор через отдельную панель модерации просматривает список всех
роликов, блокирует нарушающие правила (с указанием причины) и снимает блокировку.
Реализовано на Django 5.2 с серверным рендерингом шаблонов (Django Templates), хранением
данных в SQLite и вёрсткой на Bootstrap 5; внешние видеосервисы не используются —
файлы лежат в локальном хранилище `media/`.

## Соответствие заданию

| Требование | Как реализовано | Где в коде |
|---|---|---|
| Регистрация, авторизация, выход | `RegisterForm` (username + уникальный email + пароль с валидаторами Django), авто-вход после регистрации; `CustomLoginView` с поддержкой `?next=`; `CustomLogoutView` только по POST | `accounts/views.py`, `accounts/forms.py`, `accounts/urls.py` |
| Роли: гость / пользователь / администратор | Гость — аноним; роль хранится в `User.role` (`user` / `admin`), свойство `is_admin_role` учитывает также `is_staff`/`is_superuser`; права проверяются декораторами и миксинами | `accounts/models.py`, `videos/permissions.py` |
| Загрузка видеороликов | `VideoCreateView` (`LoginRequiredMixin`), форма `VideoForm` с проверкой расширения и размера файла, обложка-изображение через Pillow | `videos/views.py` (`VideoCreateView`), `videos/forms.py` (`VideoForm`) |
| Лайки и дизлайки | `toggle_like` (POST): первый клик создаёт оценку, повторный снимает, смена значения обновляет ту же запись; ответ JSON для AJAX и редирект для обычного POST | `videos/views.py` (`toggle_like`), `videos/models.py` (`Like`) |
| Комментарии | `add_comment` (POST, длина ≤ 2000 символов, пустой текст отклоняется), `delete_comment` — автор комментария или администратор | `videos/views.py` (`add_comment`, `delete_comment`), `videos/forms.py` (`CommentForm`) |
| Список видеороликов для администратора | `ManageVideoListView` — все видео (включая заблокированные), фильтр по статусу, поиск, сортировка по дате, счётчики; дополнительно список пользователей `ManageUserListView` | `videos/views.py` (`ManageVideoListView`, `ManageUserListView`), шаблоны `manage_video_list.html`, `manage_user_list.html` |
| Наложение ограничений на видеоролики администратором | `block_video` / `unblock_video` (POST, только админ): статус `blocked`, причина, дата и автор блокировки; заблокированное видео скрыто из каталога и отдаёт 404 посторонним | `videos/views.py` (`block_video`, `unblock_video`), `videos/models.py` (`Video.block`, `Video.unblock`) |

## Возможности

- Каталог опубликованных видео с поиском по названию и описанию (`?q=`) и сортировкой «Новые / Популярные / Просматриваемые» (`?sort=new|likes|views`).
- Пагинация: каталог и «Мои видео» — по 9 записей, панель модерации и список пользователей — по 20.
- Счётчик просмотров: инкремент через `F()` один раз за сессию и не для автора ролика.
- Страница видео: проигрыватель, обложка, лайки/дизлайки, рейтинг в процентах, комментарии, блокировка-причина для админа и автора.
- AJAX-лайки с откатом на обычный POST (`static/js/main.js`), автоскрытие flash-сообщений.
- Личный кабинет автора: «Мои видео» (все статусы), редактирование и удаление своих роликов, загрузка обложки.
- Панель модерации: фильтр «Все / Опубликованные / Заблокированные», поиск по названию, описанию и логину автора, сортировка по дате, сводка `published_count` / `blocked_count` / `total_count`, форма блокировки с обязательной причиной.
- Список пользователей в панели модерации: поиск по логину и email, число видео у каждого пользователя.
- Django-admin как «второй контур» администрирования: `VideoAdmin` с массовыми действиями «Заблокировать выбранные видео» / «Разблокировать выбранные видео», `CommentAdmin`, `LikeAdmin`, `UserAdmin` с полями `role` и `bio`.
- Ограничения загрузки: расширения `.mp4 .webm .ogg .ogv .mov .m4v .avi .mkv`, видео до 500 МБ, обложка до 5 МБ (проверка, что файл действительно изображение, через Pillow), комментарий до 2000 символов.

## Роли и права доступа

Обозначения: `200` — доступ есть; `302` — редирект на страницу входа (`LOGIN_URL = accounts:login`, с параметром `next`); `403` — `PermissionDenied`; «своё» — только для собственного объекта.

| Действие | Гость | Пользователь | Администратор |
|---|---|---|---|
| Каталог, поиск, сортировка (`videos:list`) | 200 | 200 | 200 |
| Страница видео (`videos:detail`) | 200, только опубликованные (чужое заблокированное → 404) | 200 для опубликованных и своих | 200 для любых, включая заблокированные |
| Страница «О проекте» (`home`, `/about/`) | 200 | 200 | 200 |
| Регистрация / вход (`accounts:register`, `accounts:login`) | 200 | 302 на каталог | 302 на каталог |
| Выход (`accounts:logout`, только POST) | GET → 405, POST → 302 | 302 на каталог | 302 на каталог |
| Загрузка видео (`videos:create`) | 302 | 200 | 200 |
| «Мои видео» (`videos:my`) | 302 | 200 (только свои) | 200 (только свои) |
| Редактирование / удаление видео (`videos:update`, `videos:delete`) | 302 | 200 для своих, 403 для чужих | 200 для любых |
| Лайк / дизлайк (`videos:like`) | 302 | 200 (AJAX-JSON) / 302 (обычный POST) | то же |
| Добавить комментарий (`videos:add_comment`) | 302 | 302 | 302 |
| Удалить комментарий (`videos:delete_comment`) | 302 | 302 — свой, 403 — чужой | 302 — любой |
| Панель модерации и список пользователей (`videos:manage`, `videos:manage_users`) | 302 | 403 | 200 |
| Блокировка / разблокировка (`videos:block`, `videos:unblock`) | 302 | 403 | 302 (с сообщением) |
| Django-admin (`/admin/`) | 302 | 302 | 200 (нужен `is_staff`) |

Права гостя и пользователя обеспечивают `LoginRequiredMixin`, `AuthorOrAdminMixin`,
`AdminRequiredMixin`, `@login_required` и `@admin_required`; анонимный пользователь всегда
получает редирект на вход, авторизованный без прав — `403`.

## Стек

- Python 3 (виртуальное окружение в проекте), Django 5.2 (`Django>=5.0,<6.0` в `requirements.txt`).
- Pillow (`Pillow>=10.0`) — валидация загружаемых обложек.
- SQLite (`db.sqlite3` в корне проекта).
- Django Templates (серверный рендеринг), собственные шаблоны в `templates/`.
- Bootstrap 5.3.3 и Bootstrap Icons 1.11.3 (подключены с CDN в `templates/base.html`), собственные стили `static/css/style.css` (тёмная тема) и скрипт `static/js/main.js`.
- Встроенные приложения Django: `auth`, `admin`, `sessions`, `messages`, `humanize`.

## Установка и запуск

```bash
# 1. Виртуальное окружение
python -m venv .venv
# Linux / macOS
source .venv/bin/activate
# Windows (PowerShell)
# .venv\Scripts\Activate.ps1
# Windows (cmd)
# .venv\Scripts\activate.bat

# 2. Зависимости
pip install -r requirements.txt

# 3. Схема базы данных
python manage.py migrate

# 4. (необязательно) суперпользователь для /admin/
python manage.py createsuperuser

# 5. Демонстрационные данные (идемпотентно)
python manage.py seed_demo

# 6. Запуск
python manage.py runserver
```

Сайт доступен по адресу `http://127.0.0.1:8000/`. Файлы из `media/` раздаются dev-сервером
(`static(settings.MEDIA_URL, ...)` в `config/urls.py` работает только при `DEBUG = True`).

## Демо-аккаунты

Создаются командой `python manage.py seed_demo` (повторный запуск не дублирует записи:
используются `get_or_create` / `update_or_create`, пароли переустанавливаются при необходимости).

| Логин | Пароль | Роль |
|---|---|---|
| `admin` | `admin12345` | Администратор (`role=admin`, `is_staff=True`, `is_superuser=True`) |
| `alice` | `alice12345` | Пользователь |
| `bob` | `bob12345` | Пользователь |

Команда дополнительно наполняет базу: 8 видео (7 опубликованных, 1 заблокированное —
«Заброшенный завод: исследование»), 14 лайков/дизлайков, 8 комментариев, разные даты загрузки.

## Маршруты

Корневой `config/urls.py`:

| URL | Имя | Описание |
|---|---|---|
| `/admin/` | — | Django-admin |
| `/accounts/...` | — | включение `accounts.urls` |
| `/about/` | `home` | Страница «О проекте» (`home.html`, `TemplateView`) |
| `/...` | — | включение `videos.urls` (корень сайта) |
| `/media/<path>` | — | Раздача загруженных файлов при `DEBUG = True` |

`videos/urls.py` (`app_name = "videos"`):

| URL | Имя | Описание |
|---|---|---|
| `/` | `videos:list` | Каталог опубликованных видео: поиск, сортировка, пагинация |
| `/upload/` | `videos:create` | Загрузка нового видео |
| `/my/` | `videos:my` | Видео текущего пользователя (все статусы) |
| `/manage/` | `videos:manage` | Панель модерации: все видео, фильтр, поиск, счётчики |
| `/manage/users/` | `videos:manage_users` | Список пользователей |
| `/manage/<pk>/block/` | `videos:block` | Заблокировать видео (POST, админ) |
| `/manage/<pk>/unblock/` | `videos:unblock` | Снять блокировку (POST, админ) |
| `/<pk>/` | `videos:detail` | Страница видео |
| `/<pk>/edit/` | `videos:update` | Редактирование (автор или админ) |
| `/<pk>/delete/` | `videos:delete` | Удаление (автор или админ) |
| `/<pk>/like/` | `videos:like` | Лайк/дизлайк (POST, AJAX или редирект) |
| `/<pk>/comment/` | `videos:add_comment` | Добавить комментарий (POST) |
| `/comment/<pk>/delete/` | `videos:delete_comment` | Удалить комментарий (POST) |

`accounts/urls.py` (`app_name = "accounts"`):

| URL | Имя | Описание |
|---|---|---|
| `/accounts/register/` | `accounts:register` | Регистрация с автоматическим входом |
| `/accounts/login/` | `accounts:login` | Вход (`?next=` поддерживается) |
| `/accounts/logout/` | `accounts:logout` | Выход (только POST) |

## Структура проекта

```
videohost/
├── manage.py                  # точка входа Django
├── requirements.txt           # Django>=5.0,<6.0 и Pillow>=10.0
├── .gitignore                 # исключения: __pycache__, db.sqlite3, /media/, venv
├── README.md                  # этот файл
├── config/                    # настройки проекта
│   ├── settings.py            # SQLite, AUTH_USER_MODEL, MEDIA/STATIC, лимиты 500 МБ
│   ├── urls.py                # admin/, accounts/, /about/, корень = каталог видео
│   ├── asgi.py / wsgi.py      # точки входа
├── accounts/                  # приложение пользователей
│   ├── models.py              # User(AbstractUser) + role, bio, is_admin_role
│   ├── forms.py               # RegisterForm, LoginForm
│   ├── views.py               # register, CustomLoginView, CustomLogoutView
│   ├── urls.py                # register/, login/, logout/
│   ├── admin.py               # UserAdmin с полями role и bio
│   ├── tests.py               # 14 тестов: регистрация, вход/выход, роли
│   └── migrations/            # 0001_initial.py
├── videos/                    # приложение видео
│   ├── models.py              # Video (+ block/unblock, счётчики), Like, Comment
│   ├── forms.py               # VideoForm, CommentForm, BlockVideoForm
│   ├── views.py               # каталог, деталь, CRUD, лайки, комментарии, модерация
│   ├── permissions.py         # admin_required, AdminRequiredMixin, AuthorOrAdminMixin
│   ├── urls.py                # маршруты приложения (см. таблицу выше)
│   ├── admin.py               # VideoAdmin с bulk-действиями, CommentAdmin, LikeAdmin
│   ├── tests.py               # 151 тест: доступы, загрузка, лайки, комментарии, модерация
│   ├── management/commands/seed_demo.py  # идемпотентное наполнение демо-данными
│   └── migrations/            # 0001_initial.py
├── templates/                 # шаблоны
│   ├── base.html              # каркас: navbar, сообщения, footer, Bootstrap 5 CDN
│   ├── home.html              # страница «О проекте» (/about/)
│   ├── accounts/              # login.html, register.html
│   └── videos/                # video_list, video_detail, video_form, my_videos,
│                              # manage_video_list, manage_user_list,
│                              # video_confirm_delete, includes/video_card.html
├── static/
│   ├── css/style.css          # собственная тёмная тема
│   └── js/main.js             # AJAX-лайки, drop-zone, автоскрытие сообщений
└── media/                     # пользовательские файлы (в .gitignore)
    ├── videos/.gitkeep        # загруженные видеофайлы
    └── thumbnails/.gitkeep    # обложки
```

## Модели

| Модель | Ключевые поля | Примечания |
|---|---|---|
| `accounts.User` | `username`, `email`, `password`, `role` (`user`/`admin`), `bio`, флаги `is_staff`/`is_superuser` | Наследник `AbstractUser`; свойства `is_admin_role`, `display_role`; `AUTH_USER_MODEL = "accounts.User"` |
| `videos.Video` | `title` (200), `description`, `author` → User, `file` (`upload_to="videos/%Y/%m/"`), `thumbnail` (`thumbnails/%Y/%m/`), `views_count`, `status` (`published`/`blocked`), `block_reason`, `blocked_at`, `blocked_by`, `created_at`, `updated_at` | Сортировка по `-created_at`, индекс `(status, -created_at)`; методы `block()`/`unblock()`, свойства `is_blocked`, `likes_count`, `dislikes_count`, `comments_count`, `rating` |
| `videos.Like` | `user` → User, `video` → Video, `value` (`1` — нравится, `-1` — не нравится), `created_at` | `unique_together = ("user", "video")` — одна оценка на пользователя и видео |
| `videos.Comment` | `video` → Video, `author` → User, `text`, `created_at`, `is_deleted` (default `False`) | Сортировка по `created_at`; в интерфейсе и подсчётах учитываются только `is_deleted=False` |

## Тесты

```bash
python manage.py test                      # все тесты: 165
python manage.py test videos               # только приложение videos (151)
python manage.py test accounts             # только приложение accounts (14)
python manage.py test videos.tests.LikeApiTests        # один класс
python manage.py test videos.tests.LikeApiTests.test_repeated_like_toggles_off   # один тест
```

Итого 165 тестов (151 в `videos/tests.py` + 14 в `accounts/tests.py`), все проходят.
Покрытие:

- Доступы гостя: редиректы на вход, 404 на заблокированное чужое видео, 403 для пользователя на админ-разделах.
- Загрузка и владение: создание видео, валидация расширения/размера, редактирование и удаление только автором или админом.
- Видимость заблокированных видео для разных ролей.
- Панель модерации: фильтр по статусу, поиск, сортировка, счётчики, блокировка с причиной и разблокировка, список пользователей.
- Лайки: создание, toggle-снятие, переключение like ↔ dislike одной записью, агрегаты, AJAX-JSON и не-AJAX редирект, некорректное значение.
- Комментарии: добавление, пустой и слишком длинный текст, удаление автором/админом, 403 для постороннего.
- Счётчик просмотров (однократность в сессии, не для автора), каталог (поиск, сортировка, пагинация).
- Формы `VideoForm`, `CommentForm`, `BlockVideoForm` и вспомогательные методы моделей (`block`/`unblock`, `rating` и др.).
- Аккаунты: регистрация (роль `user`, авто-вход, дубли email, слабый пароль), вход/выход, `?next=`, роли и флаги.

## Ограничения учебного проекта

- `DEBUG = True`, `ALLOWED_HOSTS = ["*"]`, `SECRET_KEY` хранится прямо в `config/settings.py` — недопустимо для эксплуатации.
- SQLite (`db.sqlite3`) — одна локальная база, без репликации и конкурентной нагрузки.
- Видео и обложки раздаются dev-сервером Django (`static()` при `DEBUG`); для продакшена нужен отдельный веб-сервер (nginx) и `collectstatic`.
- Нет транскодинга, HLS/DASH-потоковой трансляции, автоматической генерации превью и сжатия — файл отдаётся «как загружен»; обложка загружается пользователем вручную.
- `is_deleted` есть в модели `Comment`, но интерфейс удаляет комментарии физически (`comment.delete()` в `delete_comment`); флаг используется только как фильтр в подсчётах и в админке, поэтому «мягкого» удаления с восстановлением фактически нет.
- При удалении видео через `videos:delete` запись удаляется каскадно (лайки, комментарии), но сам файл из `media/` автоматически с диска не удаляется.
- Нет подтверждения email, восстановления пароля по почте, ограничения частоты запросов и антиспама.
- Bootstrap и иконки подключены с CDN — интерфейс требует доступа в интернет.
- Прямых тестов Django-admin (массовые действия `block_videos`/`unblock_videos`) нет: покрыты основная логика приложения и её права доступа.
