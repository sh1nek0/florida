# FLORIDA

**One Player. All Games. One Rating.**

[Сайт](https://sh1nek0.github.io/florida/) · [Публичный код](https://github.com/sh1nek0/florida) · ранняя версия 0.1.0

Опубликованный срез: **476 профилей, 82 турнира, 3 источника с данными**.
[Результат и ограничения версии](docs/release-notes.md).

Бесплатная открытая платформа статистики спортивной мафии. React + TypeScript
на GitHub Pages; независимые Python Collector и Core; SQLite и статический JSON.

## Что готово

- [Исследование всех пяти источников](docs/sources/README.md), с проверенными
  URL, ограничениями доступа и правилами сбора.
- [Архитектура, ER, C4 и Sequence](docs/architecture.md),
  [методика FGR v0.1.0](docs/rating.md), правила разработки в [AGENTS.md](AGENTS.md).
- Адаптеры публичных сводок MafiaUniverse и Go Mafia; проверенный импорт рейтинга Media Game с
  исходной статистикой; диагностика Wake Up Mafia; явно отключённая Polemica.
- HTTPX, проверка robots, ограничение частоты, условные запросы и кэш,
  курсоры найденной пагинации, изоляция ошибок, журнал запусков.
- SQLite upsert, история псевдонимов и рейтингов, ручной identity mapping,
  консервативная дедупликация, воспроизводимый FGR и JSON-экспорт.
- Адаптивный интерфейс: поиск, каталог, профили, сравнение до 4 игроков,
  турниры, методика и статусы. ECharts подключается лениво.
- Тесты ядра и доступа; workflows test / collect / backfill / deploy.

**Это рабочая основа MVP, а не завершённый агрегатор игровых протоколов.**
Полные игры и роли не подключены: у источников есть авторизация, техническая
недоступность или ограничения сбора. Никаких синтетических production-данных.
FGR остаётся null до импорта подходящих протоколов; ELO/MSL платформ не выдаются
за FGR. Backfill сейчас обходит только доступные каталоги и не подтверждает
полный охват 12 месяцев. GitHub Pages опубликован, долговременное приватное состояние и расписания
настроены. Полный спортивный MVP требует доступных разрешённых протоколов.

## Быстрый запуск

Python 3.11+ и Node.js 22+:

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install -e ".[dev]"
npm ci --prefix web
python -m core.export
npm run dev --prefix web
```

Для Linux/macOS активация: `source .venv/bin/activate`.
`core.export` создаёт честный пустой каталог, если локальная база ещё пуста.
Открыть напечатанный Vite URL (по умолчанию http://127.0.0.1:5173/).
Отдельный сервер данных, регистрация и API-ключи для локального запуска не нужны.

Сбор реальных публичных данных:

```powershell
python -m collector.runner --source all --kind all --max-pages 4
python -m collector.runner --source mafiauniverse --kind ratings --max-pages 4
python -m collector.runner --source media_game --kind tournaments --since 2025-12-13T00:00:00+03:00
```

По умолчанию запрашиваются последние 365 дней, но сводки не позволяют
применить исторический фильтр: это ограничение явно отмечено в данных.
`--since` задаёт желаемую нижнюю границу, а не обещание полного backfill.
`--restart` сбрасывает текущий каталог на первую страницу; без него используется
сохранённый курсор. `--refresh` перепроверяет HTTP-кэш.

На этом Windows-хосте Python HTTPX не установил соединения с частью источников,
тогда как нативный TLS curl получил публичные страницы. Для такой диагностики:

```powershell
python -m collector.runner --source all --kind all --max-pages 1 --transport curl
```

Это только смена HTTP-транспорта: URL, TLS-проверка, robots, задержки и запреты
остаются теми же. Нет impersonation, прокси, cookies, обхода CAPTCHA или входа.
В CI используется HTTPX. Polemica ни в одном режиме не отправляет запросы.

## Проверки и сборка

```powershell
python -m pytest -q
npm run build --prefix web
```

Проверка UI в установленном Microsoft Edge (опционально):

```powershell
python -m pip install -e ".[browser]"
python scripts/smoke_web.py
```

Сначала запустить Vite. Скрипт проверяет поиск, профили, сравнение, FGR-пулы,
турниры, методику, мобильное меню и отсутствие горизонтального переполнения.
Снимки и отчёт сохраняются только в `.local/qa/`. Edge должен быть уже установлен.

Production build: `web/dist/`. Hash-маршруты поддерживают прямые ссылки на
GitHub Pages. `VITE_BASE_PATH` задаёт базовый путь; по умолчанию относительный `./`.
JSON формируется до сборки; профили и каталог разбиты на небольшие сегменты.
`web/public/data/` — управляемый каталог, вручную файлы туда не добавлять.
Он и локальная база исключены из Git; Actions публикует только готовый artifact.

## Объединение и исключение игроков

`data/mappings/identity.json`:

```json
{
  "assignments": {
    "mafiauniverse:<verified-id>": "<same-confirmed-Florida-UUID>",
    "go_mafia:<verified-id>": "<same-confirmed-Florida-UUID>"
  },
  "never_merge": []
}
```

Один UUID объединяет; разные UUID разделяют. Нужны независимые доказательства,
например подтверждение игрока и совпадающая турнирная история. Совпадение ника
создаёт только приватного кандидата на проверку. `never_merge` запрещает пары.
После правки выполнить `python -m core.export`: полный replay обновит производные
данные. В `privacy.json` доступны `excluded_accounts`, `excluded_players` и
allowlisted `corrections` (`nickname`, `aliases`, `clubs`). Старая выгрузка
исключённого профиля физически удаляется при следующем экспорте.
Подробности: [PRIVACY.md](PRIVACY.md).

## Публикация на GitHub Pages

1. Создать публичный репозиторий с этим кодом и default branch `main`.
2. Создать **отдельный приватный репозиторий** состояния с начальным commit.
   SQLite, HTTP-кэш и курсоры хранятся только там. Репозиторий состояния нельзя
   переводить в публичный. Его история тоже должна учитываться при удалении данных.
3. В публичном репозитории установить Actions variable `FLORIDA_STATE_REPOSITORY`
   (`owner/private-state`) и secret `FLORIDA_STATE_SSH_KEY` — приватный SSH-ключ отдельного writable deploy key,
   привязанного только к приватному репозиторию состояния. Ключ не помещать в исходники. Персональный OAuth/PAT не нужен в Actions secrets.
4. Settings → Pages → Source: GitHub Actions. Окружение `github-pages` должно
   разрешать публикацию с `main`.
5. Запустить Collect вручную. Он проверит приватность state repo, восстановит
   состояние, выполнит тесты и сбор, запишет состояние, экспортирует и опубликует сайт.

Без private state setup collect завершается до запроса источников, а deploy
может публиковать приложение с пустым каталогом. Подключение состояния после
первого deploy не требует изменений архитектуры. Расписания: данные и рейтинги
каждые 6 часов, турниры каждые 12 часов, профили по понедельникам. GitHub cron
может задерживаться; это не гарантия времени доставки. Все writer workflows
используют общую concurrency group, локальный процесс — FileLock + SQLite WAL.
GitHub Actions cache используется только для npm, никогда как единственный store.

Публичный Pages и лимиты Actions могут быть доступны бесплатно; обязательных
платных сервисов нет. Действуют ограничения аккаунта и платформ:
[GitHub Pages workflows](https://docs.github.com/en/pages/getting-started-with-github-pages/using-custom-workflows-with-github-pages),
[GITHUB_TOKEN](https://docs.github.com/en/actions/tutorials/authenticate-with-github_token),
[Vite deployment](https://vite.dev/guide/static-deploy.html#github-pages).

## Следующие необходимые этапы

1. Получить разрешённый доступ к полным протоколам и сохранить тестовые
   обезличенные примеры их реальной схемы; расширить адаптеры без угадывания API.
2. Установить причину недоступности Wake Up Mafia и Media Game из runner,
   проверить лицензионные условия массовой републикации каждого источника.
3. Согласовать разрешение Polemica, если её данные нужны в общем покрытии.
4. Загрузить 12 месяцев протоколов, проверить identity/dedup вручную и
   откалибровать FGR по ролям и режимам; дополнить анализом неопределённости.
5. Расширить контроль полноты и проверить результаты плановых обновлений.

Код распространяется под MIT. Лицензия на код не распространяется на данные,
бренды, изображения и базы сторонних платформ.
