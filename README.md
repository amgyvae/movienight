<div align="center">

# 🎬 Movie Night

**Выберите фильм на всех, а не спорьте полвечера.**

Друзья собираются в комнате, каждый приносит свои оценки, а сервис подбирает кандидатов и устраивает голосование лайками, пока не найдётся фильм, который устроит большинство.

![Python](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)
![Django](https://img.shields.io/badge/Django-5.2-092E20?logo=django&logoColor=white)
![DRF](https://img.shields.io/badge/DRF-3.18-A30000)
![Celery](https://img.shields.io/badge/Celery-5.7-37814A?logo=celery&logoColor=white)
![Redis](https://img.shields.io/badge/Redis-cache%20%26%20broker-DC382D?logo=redis&logoColor=white)
![i18n](https://img.shields.io/badge/языки-EN%20·%20RU%20·%20KK-6B1D34)

<img src="docs/screenshots/site-home.png" alt="Главная страница Movie Night" width="820">

</div>

---

## Содержание

1. [Как это работает](#как-это-работает)
2. [Возможности](#возможности)
3. [Как выглядит](#как-выглядит)
4. [Команда](#команда)
5. [Архитектура](#архитектура)
6. [Быстрый старт](#быстрый-старт)
7. [Настройки и переменные окружения](#настройки-и-переменные-окружения)
8. [Проверка](#проверка)
9. [Структура проекта](#структура-проекта)

---

## Как это работает

```
Оценки (Letterboxd, ручной ввод)  ──►  Профиль вкуса каждого участника
                                              │
Друзья создают комнату и заходят по коду ─────┤
                                              ▼
                              Подбор кандидатов на группу (Celery)
                                              │
                                              ▼
                      Раунд голосования: лайк или дизлайк каждому фильму
                                              │
                     есть лайки ──► победитель    нет лайков ──► новый раунд (до 3)
```

1. **Оценки.** Каждый участник вносит оценки фильмов или импортирует их файлом из Letterboxd. Оценки приводятся к шкале 0–10.
2. **Комната.** Владелец создаёт комнату, получает короткий код и зовёт друзей. Участники отмечают, что готовы.
3. **Кандидаты.** Когда все готовы, фоновая задача подбирает фильмы, которые подходят группе, и считает групповой балл.
4. **Голосование.** Каждый ставит лайк или дизлайк. Побеждает фильм с наибольшим числом лайков. Если лайков нет, запускается следующий раунд, всего их не больше трёх.

## Возможности

- **Аккаунты.** Вход по email, JWT-токены, подтверждение почты одноразовым кодом, друзья (заявки, принятие, отклонение).
- **Каталог фильмов.** Фильмы, жанры, актёры и режиссёры, импорт из TMDB, постеры.
- **Оценки и вкус.** Оценки пользователей, список «посмотреть позже», импорт из Letterboxd, профиль вкуса по жанрам и людям.
- **Комнаты.** Вход по коду, статусы `open → voting → finished`, приглашения друзей письмом на языке получателя, защита от подбора кода.
- **Голосование.** Раунды, кандидаты с групповым баллом, один голос на кандидата, итог раунда.
- **Три языка.** Интерфейс API, письма и тексты ошибок на английском, русском и казахском; язык берётся из профиля пользователя или заголовка запроса.
- **Фоновые задачи.** Celery и Beat: подбор кандидатов, письма, закрытие устаревших комнат и сессий, импорт.
- **Кэш и лимиты.** Redis для кэша и ограничения частоты запросов (rate limit) в чувствительных местах.
- **Админка и мини-сайт.** Тема админки на Jazzmin и набор страниц для просмотра данных в браузере (см. ниже).

## Как выглядит

### Мини-сайт

Страницы только для чтения: удобно показать на защите, что лежит в базе, не открывая Postman. Каталог открыт всем, комнаты и голосование видят только сотрудники (staff).

| Каталог | Страница фильма |
|---|---|
| <img src="docs/screenshots/site-catalog.png" alt="Каталог фильмов"> | <img src="docs/screenshots/site-movie.png" alt="Страница фильма"> |

| Комнаты в виде билетов | Голосование в комнате |
|---|---|
| <img src="docs/screenshots/site-rooms.png" alt="Список комнат"> | <img src="docs/screenshots/site-room.png" alt="Раунд голосования"> |

<details>
<summary>Мобильная версия</summary>

<img src="docs/screenshots/site-mobile.png" alt="Мобильная версия" width="300">

</details>

### Админка

<img src="docs/screenshots/admin-dashboard.png" alt="Админка Movie Night" width="820">

Адреса после запуска: `/` главная, `/movies/` каталог, `/rooms/` комнаты (staff), `/en/admin/` админка (`/ru/admin/`, `/kk/admin/` на других языках). API живёт под `/api/<приложение>/v1/...`, например `/api/users/v1/users/login`.

> На скриншотах сайта показаны демонстрационные данные.

## Команда

Проект сделан командой из пяти человек в рамках курса Django (endterm). Каждый отвечает за своё приложение: модели, API, права доступа, Redis, Celery и переводы.

**Team Lead:** Sharipzhan Margulan
**Backend Developers:** Nuray Aitbazar, Diana Beisenbayeva, Amina Yegenberdiyeva, Eraly Amankulov

| Участник | Роль | Что сделал |
|---|---|---|
| **Sharipzhan Margulan** | Team Lead | Инфраструктура проекта (`core`): настройки и окружения, декораторы для ViewSet, ответ и пагинация, свой декоратор rate limit на Redis, Celery и Beat. Приложение `users`: регистрация, вход, JWT, одноразовые коды, чёрный список токенов, язык пользователя в Redis и middleware, друзья, права, переводы. Админка на Jazzmin и мини-сайт. Сборка проекта и слияние веток. |
| **Nuray Aitbazar** | Backend Developer | Приложение `movies`: API, права, Redis, Celery-задачи, импорт из TMDB, переводы. В `preferences` создала начальные модели. |
| **Amina Yegenberdiyeva** | Backend Developer | Приложение `preferences`: оценки, список «посмотреть позже», импорт из Letterboxd, профиль вкуса, API, права, Celery. В `movies` создала начальные модели. |
| **Diana Beisenbayeva** | Backend Developer | Приложение `rooms`: комнаты, участники, код доступа, приглашения, закрытие устаревших комнат. |
| **Eraly Amankulov** | Backend Developer | Приложение `voting`: сессии голосования, кандидаты, голоса, результаты, раунды. |

## Архитектура

| Приложение | Отвечает за |
|---|---|
| `core` | Общее для всех: базовая модель, декораторы для ViewSet, ответ и пагинация, ограничение частоты, демо-данные |
| `users` | Пользователи, аутентификация, друзья |
| `movies` | Каталог: фильмы, жанры, люди |
| `preferences` | Оценки, список желаемого, импорт, профиль вкуса |
| `rooms` | Комнаты и их участники |
| `voting` | Голосование и результаты |
| `web` | Мини-сайт для просмотра данных |

**Стек:** Django 5.2, Django REST Framework, SimpleJWT, django-redis, Celery и Celery Beat, Pillow, python-decouple, django-jazzmin, ruff. Переводы данных (названия фильмов и жанров) хранятся в колонках `*_ru` и `*_kk`, переводы интерфейса в файлах `locale/`.

## Быстрый старт

Нужны Python 3.12 и Redis.

```bash
# 1. Клонировать и создать окружение
git clone https://github.com/amgyvae/movienight.git
cd movienight
conda create -n movienight python=3.12 -y
conda activate movienight
pip install -r requirements/dev.txt

# 2. Переменные окружения (файл settings/.env, см. раздел ниже)

# 3. Запустить Redis (один раз установить)
brew install redis && brew services start redis   # macOS
# sudo apt install redis-server && sudo service redis-server start   # Ubuntu / WSL
redis-cli ping   # PONG

# 4. База и данные
python manage.py migrate
python manage.py createsuperuser
python manage.py seed_demo          # демо-данные: комната DEMO26, пароль всех пользователей Movie12345!

# 5. Сервер
python manage.py runserver
```

Фоновые задачи запускаются в отдельных терминалах:

```bash
celery -A settings worker -l info
celery -A settings beat -l info
```

Откройте http://127.0.0.1:8000/. Чтобы увидеть комнаты и голосования, войдите в `/en/admin/` под суперпользователем и вернитесь на сайт.

## Настройки и переменные окружения

Секреты лежат в `settings/.env` или `.env` в корне (в репозиторий не попадают). Все переменные начинаются с префикса `MOVIENIGHT_`, чтобы не конфликтовать с другими проектами.

| Переменная | Для чего |
|---|---|
| `MOVIENIGHT_ENV_ID` | `local` или `prod`: выбирает `settings.env.local` или `settings.env.prod` |
| `MOVIENIGHT_SECRET_KEY` | секретный ключ Django |
| `MOVIENIGHT_REDIS_URL` | адрес Redis (кеш и брокер Celery), например `redis://localhost:6379/0` |
| `MOVIENIGHT_TMDB_API_KEY` | ключ TMDB для импорта фильмов (необязательно) |

Порядок загрузки: `manage.py` → `settings/env/local.py` → `settings/base.py` → `settings/conf.py` → `settings/.env`.

## Проверка

Документация реализованного API предпочтений, формата CSV, Redis и фоновых задач:
[Preferences API](docs/preferences-api.md).

```bash
python manage.py check
python manage.py makemigrations --check   # No changes detected
ruff format apps settings
ruff check apps settings
```

Запросы к API проверяются в Postman по сценарию из руководства команды. Переводы обновляются командами `makemessages -l ru -l kk` и `compilemessages`.

## Структура проекта

```
movienight/
├── manage.py
├── apps/
│   ├── core/          # базовая модель, декораторы, пагинация, rate limit, seed_demo
│   ├── users/         # пользователи, JWT, OTP, язык, друзья
│   ├── movies/        # фильмы, жанры, люди
│   ├── preferences/   # оценки, список желаемого, профиль вкуса
│   ├── rooms/         # комнаты и участники
│   ├── voting/        # голосование и результаты
│   └── web/           # мини-сайт (шаблоны, статика)
├── settings/          # base.py, conf.py, jazzmin_conf.py, urls.py, celery.py
│   └── env/           # local.py, prod.py
├── requirements/      # base.txt, dev.txt, prod.txt
├── locale/            # переводы строк из settings
└── docs/screenshots/  # картинки для README
```

---

<div align="center">

Сделано командой Movie Night, 2026.

Team Lead: Sharipzhan Margulan
Backend Developers: Nuray Aitbazar, Diana Beisenbayeva, Amina Yegenberdiyeva, Eraly Amankulov.

</div>
