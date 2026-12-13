# Florida: архитектура MVP

Статус: начальная реализация, 13.12.2026. Основное ограничение — доступность
разрешённых игровых протоколов, см. [исследование](sources/README.md).

## Контракты модулей

**Collector** получает только публичные разрешённые документы. Каждый адаптер
возвращает типизированный Batch: аккаунты, турниры, игры, снимки исходных
рейтингов, статус, покрытие и ограничения. Отказ одного источника изолирован.
Неизвестная схема приводит к `schema_changed`, а не пустому успешному импорту.

**Core** принимает Pydantic-модели, присваивает устойчивые ID, хранит SQLite,
разрешает идентичности по явным правилам, дедуплицирует полные протоколы,
считает ролевую статистику и версионируемый FGR. Исходные суммы платформ
никогда не складываются в общую статистику. Миграции помечены `user_version`.

**Web** — React/TypeScript/Vite/Tailwind, Framer Motion и Apache ECharts.
Работает без backend, читает manifest и небольшие JSON-шарды. Hash navigation
не требует перенаправлений на GitHub Pages; Vite base учитывает путь репозитория.
Профили загружаются по требованию. Нет регистрации, трекинга и выдуманных демоданных.

## C4: контекст и контейнеры

```mermaid
flowchart LR
  user[Игрок / посетитель] --> web[Florida Web\nGitHub Pages]
  maintainer[Сопровождающий] --> rules[Identity / privacy rules]
  sources[Пять разрешённых источников] --> collector[Florida Collector\nPython / HTTPX / BeautifulSoup]
  collector --> core[Florida Core\nPydantic / SQLite]
  rules --> core
  core --> export[Публичные JSON-шарды]
  export --> web
  actions[GitHub Actions] --> collector
  actions --> core
  actions --> web
  store[Private state repository] <--> core
```

## ER (логическая модель)

Текущая SQLite-реализация хранит импортированные accounts, tournaments, games
и ratings как валидированные JSON-записи с отдельными индексированными ключами
source/external_id; состояния запусков и производные представления — отдельно.
Диаграмма показывает предметные связи, а не утверждает наличие всех физических
FK-таблиц. Ссылки участников дополнительно проверяются при экспорте: неизвестные
аккаунты и коллизии идентичности исключают игру из FGR.

```mermaid
erDiagram
  SOURCE ||--o{ PLAYER_ACCOUNT : provides
  PLAYER ||--o{ PLAYER_ACCOUNT : owns
  PLAYER ||--o{ PLAYER_ALIAS : has
  CLUB ||--o{ PLAYER_ACCOUNT : associated
  SOURCE ||--o{ TOURNAMENT : publishes
  TOURNAMENT ||--o{ GAME : includes
  GAME ||--o{ GAME_PARTICIPANT : contains
  PLAYER_ACCOUNT ||--o{ GAME_PARTICIPANT : plays
  GAME ||--o{ GAME_SOURCE : provenance
  RATING_SYSTEM ||--o{ RATING_SNAPSHOT : defines
  PLAYER_ACCOUNT ||--o{ RATING_SNAPSHOT : measured
  PLAYER ||--o{ PLAYER_STATISTICS : derives
  PLAYER_ACCOUNT ||--o{ IDENTITY_MATCH : candidate
  SOURCE ||--o{ PARSE_RUN : inspected
```

Все импортированные сущности имеют source, external_id и source_url.
Canonical ID строится UUIDv5, не зависит от ника. Source observations сохраняются
отдельно от производных canonical объектов. Пересчёт не изменяет оригинальные баллы.
Клуб и режим неизвестного значения остаются null/unknown. Результаты и роли
не восстанавливаются по средним или общим суммам.

## Sequence: обновление

```mermaid
sequenceDiagram
  participant G as Actions
  participant S as Private durable state
  participant C as Collector
  participant P as Public sources
  participant K as Core / SQLite
  participant W as Pages
  G->>S: Restore SQLite, cursors, HTTP cache
  G->>C: Collect(kind, since, page budget)
  loop Every configured source, isolated errors
    C->>P: robots.txt, conditional GET, rate limit
    P-->>C: Public HTML or explicit limitation
    C->>K: Validated batch, provenance, coverage
  end
  K->>K: Transaction + identity rules + dedup + FGR replay
  K-->>G: Sanitized JSON shards
  G->>S: Commit state atomically
  G->>W: Build and deploy static artifact
```

## Идентичность и дедупликация

Нормализация Unicode NFKC, casefold и пробелов применяется для поиска кандидатов.
Одинаковый ник даёт только кандидата для ручной проверки, не объединение.
Явные `merge`/`split` правила сопоставляют source:external_id с Florida ID;
`never_merge` запрещает пары. После изменения правил пересчитываются все
производные значения. Фотографии и распознавание лиц не используются.

Межплатформенный дубль требует совпадения режима, даты, нормализованного
турнира и клуба, номера игры/стола/раунда и полного состава с ролями после
подтверждённого identity mapping. При недостаточных признаках игра остаётся
неподтверждённой для общего рейтинга; подозрительные совпадения сохраняются
для проверки. Конфликт результата блокирует расчёт соответствующей игры.
Ложное объединение опаснее временного отсутствия значения.

## Состояние, блокировки и приватность

- SQLite WAL, foreign keys, транзакции; межпроцессная файловая блокировка на
  время записи и workflow concurrency для Actions.
- SQL upsert по source/external_id; повторные загрузки не умножают записи.
- Conditional GET с ETag/Last-Modified и TTL; доменная задержка минимум 2 s.
- Не повторять 401/403/429; учитывать Retry-After как остановку источника.
- Курсор продвигается только после успешного сохранения batch. Неизвестная
  полнота истории публикуется явно; лимит страниц не означает полную загрузку.
- Для публичного проекта исходное состояние хранится в **отдельном приватном
  GitHub-репозитории**, доступ через SSH deploy key только этого репозитория. Никаких raw dumps в публичном
  Git; Actions cache не является постоянным хранилищем. Без private state setup
  scheduled collect останавливается с понятной ошибкой до запроса источников.
- Публичный build не содержит SQLite, cache, raw HTML, секретов, ФИО, пола,
  фото и контактов. Ник и спортивные показатели публикуются с provenance.
- Исключения по аккаунту/Florida ID и коррекции обрабатываются перед экспортом.
  Публичные старые artifacts/deployments требуют отдельного удаления при запросе
  на исключение; нельзя обещать удалить чужие копии.

## Поэтапный релиз

1. Документы исследования, контракты, ядро с тестами и честная диагностика источников.
2. Реальные сводные таблицы и каталоги; исходные рейтинги отображаются отдельно.
3. Разрешённые полные игровые протоколы: новый исследованный импорт и fixture.
4. Backfill 12 месяцев, ручная проверка identity/dedup, анализ смещения ролей
   и сравнимости режимов. Только после этого содержательный общий FGR.
5. Подключение GitHub, private state, публичный репозиторий и Pages deployment.

Наличие рабочего интерфейса и зелёных тестов не означает завершённый сбор
протоколов. Критерии полного MVP остаются открыты до проверки реальных данных.
