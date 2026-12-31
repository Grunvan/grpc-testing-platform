# grpc-testing-platform

Платформа автотестирования для gRPC-микросервисов на Python с PostgreSQL, Kafka, Allure-отчётностью, контрактными и нагрузочными тестами.

*English summary: A test automation platform and reference system under test consisting of three Python gRPC microservices (Accounts, Payments, Notifications) backed by PostgreSQL and Kafka (KRaft), with a pytest framework covering unit, protobuf contract, integration, end-to-end, and Locust load testing.*

## Что внутри

### Тестируемая система (`src/grpc_platform`)

Три gRPC-сервиса с общими protobuf-схемами в `proto/platform/v1`, health check (`grpc.health.v1`), server reflection и структурированным логированием (`structlog`):

- **accounts** (`:50051`) — создание, получение, список с фильтрацией и пагинацией, изменение баланса и статуса счёта (ACTIVE / FROZEN).
- **payments** (`:50052`) — переводы между счетами в транзакции с блокировкой строк (`SELECT ... FOR UPDATE`), идемпотентность по `idempotency_key`, валидация с корректными gRPC-статусами, server-streaming `WatchPaymentStatus` и публикация событий в Kafka (`payments.events`).
- **notifications** (`:50053`) — фоновый Kafka-консьюмер, дедупликация по `(event_id, account_id)`, сохранение уведомлений в PostgreSQL и gRPC API для чтения и отметки прочитанными.

Хранение — PostgreSQL (SQLAlchemy 2.x + миграции Alembic). Брокер сообщений — Apache Kafka в режиме KRaft (без ZooKeeper).

### Архитектура

```mermaid
flowchart LR
    Tests[pytest + platform_tests] -->|gRPC + Allure interceptor| Acc[accounts :50051]
    Tests -->|gRPC + streaming| Pay[payments :50052]
    Tests -->|gRPC| Notif[notifications :50053]
    Tests -->|SQLAlchemy| PG[(PostgreSQL :5432)]
    Tests -->|Kafka listener| Kafka[(Kafka KRaft :9092)]

    Acc --> PG
    Pay --> PG
    Pay -->|payments.events| Kafka
    Kafka -->|consumer group| Notif
    Notif --> PG
```

### Тестовый фреймворк (`platform_tests/`)

- **clients/** — типизированные gRPC-клиенты и клиентский интерцептор (`AllureGrpcInterceptor`), прикрепляющий метод, метаданные, JSON-представление запроса/ответа, статус и время выполнения к отчёту Allure.
- **db/** — `DatabaseHelper` для прямых проверок состояния таблиц `accounts`, `payments`, `notifications`.
- **kafka/** — `KafkaEventListener` с ожиданием нужного события по предикату и таймауту.
- **factories/** — генераторы тестовых данных на базе `Faker`.
- **contracts/** — проверка стиля protobuf-дескрипторов и обратной совместимости против сохранённого baseline (`baseline.json`).
- **utils/** — `wait_until` для асинхронных проверок и `expect_grpc_error` для проверки gRPC-кодов и текста ошибки.

## Слои тестирования

| Слой | Путь | Инфраструктура | Что проверяется |
| --- | --- | --- | --- |
| Unit | `tests/unit/` | Не требуется | Бизнес-логика сервисов с in-memory фейками, SQLAlchemy-репозитории на SQLite in-memory, сериализация событий, ретраи, фабрики, Allure-интерцептор |
| Contract | `tests/contract/` | Не требуется | Правила именования protobuf-схем и отсутствие breaking changes относительно `baseline.json` |
| Integration / E2E | `tests/integration/` | Docker Compose | Health checks, server reflection, CRUD и валидация, идемпотентность (включая конкурентные запросы), server-streaming, публикация и потребление Kafka, сквозные сценарии и сохранение балансов при параллельных переводах |
| Load | `load/locustfile.py` | Docker Compose | Нагрузочный сценарий Locust для `PaymentsService` (CreatePayment / GetPayment) поверх gRPC + gevent |

### Маркеры pytest

- `smoke` — быстрые проверки базовой работоспособности
- `regression` — основное функциональное покрытие и негативные кейсы
- `contract` — проверка protobuf-контрактов
- `db` — тесты с прямыми проверками БД
- `kafka` — тесты с проверкой событий Kafka и консьюмера
- `e2e` — межсервисные сквозные сценарии
- `slow` — конкурентные и streaming-тесты

## Локальный запуск

Установка зависимостей (Python 3.11+):

```bash
python -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
```

Перегенерация protobuf-стабов:

```bash
make gen
```

Линтинг, типизация, unit- и контрактные тесты (без Docker):

```bash
make lint
make typecheck
make test-unit
```

Запуск окружения и интеграционных / E2E тестов:

```bash
make up
make test-int
make load
make down
```

Просмотр отчёта Allure (при установленном Allure CLI):

```bash
make allure
```

## CI

GitHub Actions (`.github/workflows/ci.yml`) запускает три джобы на каждый push в `main` и pull request:

1. **lint** — `ruff check`, `ruff format --check` и `mypy`.
2. **unit-and-contract** — матрица Python 3.11 и 3.12, параллельный запуск через `pytest-xdist`, отчёт о покрытии с порогом 60%, выгрузка `coverage.xml` и Allure-результатов в артефакты.
3. **integration** — поднимает полный стек через `docker compose up -d --build --wait`, прогоняет `tests/integration`, затем выполняет короткий headless smoke-прогон Locust и выгружает Allure-результаты в артефакты.
