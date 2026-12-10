# Локальная инфраструктура

Требования: Docker Engine/Desktop с Compose v2, поддерживающим `up --wait`,
и свободные локальные порты 8080, 8000, 5432, 9000 и 9001. Другие порты можно задать
в `.env`. Все команды ниже выполняются из корня репозитория.

## Сервисы

| Сервис | Назначение | Проверка готовности |
| --- | --- | --- |
| `web` | Сборка frontend, которую раздаёт nginx; `/api` проксируется в `api` | `GET /` |
| `api` | Контейнер Python/FastAPI, работающий без прав root | `/api/v1/health` |
| `worker` | Анализ, нарезка клипов и удаление файлов по задачам из PostgreSQL | Сквозные тесты `smoke_upload.py` и `smoke_clips.py` |
| `postgres` | PostgreSQL 17 с данными в постоянном томе | `pg_isready` |
| `migrate` | Применение миграций до запуска API и worker | Успешный выход с кодом 0 |
| `minio-init` | Создание локального закрытого бакета | Успешный выход с кодом 0 |
| `minio` | Локальное S3-совместимое объектное хранилище | `/minio/health/ready` |

`web` стартует после готовности API. Браузер работает с одним адресом
http://localhost:8080: nginx отдаёт страницы и передаёт запросы `/api` в контейнер
`api` потоком, без буферизации, поэтому CORS не нужен, а видео до 20 ГиБ не
задерживается в прокси. Режим работы клиента с API задаёт `VITE_API_MODE`
(подробно — в `frontend/README.md`); он встраивается при сборке образа.

API запускается после успешной проверки PostgreSQL и MinIO. Одноразовый сервис `migrate` применяет миграции Alembic; затем
API работает с PostgreSQL. Сервис `minio-init` создаёт локальный бакет, после чего API принимает загрузки в MinIO. FFmpeg установлен ради `ffprobe`, проверяющего загруженные видео.
Worker использует тот же backend-образ и запускается после миграций и
подготовки бакета. Очередь хранится в PostgreSQL. Worker скачивает видео
по ссылкам через yt-dlp. Звук он извлекает через ffmpeg прямо из MinIO по подписанной
ссылке, без копирования оригинала, и отправляет его в Groq. Тот же процесс генерирует
MP4 по запросу и очищает файлы удалённых видео и проектов.

MinIO собирается из официального исходного кода закреплённого выпуска
[`RELEASE.2025-10-15T17-29-55Z`](https://github.com/minio/minio/releases/tag/RELEASE.2025-10-15T17-29-55Z).
Community Edition распространяется в виде исходного кода, а прежние публичные
контейнерные образы недоступны. Отдельный многоэтапный Dockerfile использует
рекомендованный способ установки из исходников; Go нужен только при сборке.
Первая сборка загружает модули Go и может занять несколько минут.

## Запуск и проверка

```sh
cp .env.example .env
docker compose --env-file .env -f infra/docker-compose.yml config --quiet
docker compose --env-file .env -f infra/docker-compose.yml up --build --wait
docker compose --env-file .env -f infra/docker-compose.yml ps
curl --fail http://localhost:8000/api/v1/health
curl --fail http://localhost:8080/api/v1/health
curl --fail http://localhost:8000/openapi.json
curl --fail http://localhost:9000/minio/health/ready
docker compose --env-file .env -f infra/docker-compose.yml exec -T postgres sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -c "SELECT 1;"'
docker compose --env-file .env -f infra/docker-compose.yml exec -T api python - < backend/tests/integration/smoke_upload.py
docker compose --env-file .env -f infra/docker-compose.yml exec -T api python - < backend/tests/integration/smoke_clips.py
```

Если `.env` уже настроен, не перезаписывайте его примером. При изменении
`APP_PORT` или `MINIO_PORT` скорректируйте адреса в командах проверки.
Внутри Compose API всегда слушает `0.0.0.0`; `APP_HOST` управляет запуском Python
непосредственно на компьютере. Опубликованные порты привязаны к `127.0.0.1`.

Просмотр логов и остановка с сохранением данных:

```sh
docker compose --env-file .env -f infra/docker-compose.yml logs --tail=100
docker compose --env-file .env -f infra/docker-compose.yml down
```

## Переменные окружения и адреса

Compose читает корневой `.env`, явно указанный в команде. Не добавляйте его в Git.
Задайте `POSTGRES_DB`, `POSTGRES_USER`, `POSTGRES_PASSWORD`, `MINIO_ROOT_USER`
и `MINIO_ROOT_PASSWORD`; пример содержит значения для локальной разработки.
Полный вывод конфигурации Compose содержит эти значения, поэтому не публикуйте его.

`WEB_PORT`, `APP_PORT`, `POSTGRES_PORT`, `MINIO_PORT` и `MINIO_CONSOLE_PORT` задают порты,
доступные с компьютера. Контейнеры обращаются к `postgres:5432`
и `http://minio:9000`; программы на компьютере — к `localhost`
с соответствующим опубликованным портом.

`DATABASE_URL` используется API, worker и Alembic, а `S3_*` — адаптером хранилища.
`HIGHLIGHT_MIN_SCORE` передаётся API и worker. `PROCESSING_TIMEOUT_SECONDS`
ограничивает длительность попытки обработки в worker. `CLIP_TIMEOUT_SECONDS`
задаёт лимит времени генерации клипа.
В локальном `.env` задаётся `GROQ_API_KEY`, а при необходимости модели
`GROQ_STT_MODEL` и `GROQ_LLM_MODEL`. По умолчанию используются
`whisper-large-v3-turbo` и `openai/gpt-oss-120b`. При пустом ключе остальной
стек запускается, а задачи обработки завершаются с сообщением о настройке.
Учётные данные должны совпадать с настройками PostgreSQL и MinIO; специальные
символы в URL базы нужно кодировать. Изменение `POSTGRES_*` не меняет учётные
данные в существующем томе базы. Для этого измените роль через SQL либо явно
сбросьте ненужные локальные данные.

## MinIO и Cloudflare R2

Откройте http://localhost:9001 и войдите с `MINIO_ROOT_USER`
и `MINIO_ROOT_PASSWORD` из `.env`. Одноразовый `minio-init` создаёт бакет `S3_BUCKET`
(по умолчанию `cliphunter`) только в локальном MinIO и не открывает публичный
доступ. При повторном запуске существующий бакет сохраняется. API не меняет
настройки доступности и не создаёт бакеты самостоятельно.

Для использования R2 укажите S3-адрес аккаунта
в `S3_ENDPOINT_URL`, установить `S3_REGION=auto` и передать учётные данные
с доступом к нужному бакету через `S3_ACCESS_KEY` и `S3_SECRET_KEY`.
Тот же адаптер использует S3 API без изменения бизнес-логики. Бакет R2
должен быть создан заранее; локальный `minio-init` всегда работает только
с `http://minio:9000` и учётными данными MinIO. Для проверки R2 нужны ваши ключи;
автоматические тесты используют MinIO. `S3_PUBLIC_ENDPOINT_URL` — адрес, по
которому браузер скачивает подписанные клипы. В Compose по умолчанию это
`http://localhost:<MINIO_PORT>`. Для R2 укажите S3 API endpoint аккаунта.
[Подписанные ссылки Cloudflare R2](https://developers.cloudflare.com/r2/api/s3/presigned-urls/)

Локальный Compose использует MinIO. Для запуска с R2 подготовлена отдельная
конфигурация.

## Сквозная проверка MVP

Выполните команды из корня репозитория. Они поднимают отдельный Compose со
своими томами для PostgreSQL и MinIO. Worker с моком получает задачи из этой
тестовой базы. Тест отправляет запросы через nginx, загружает WebM и обрабатывает его
с реальными ffmpeg, PostgreSQL и MinIO. Транспорт Groq подменяется внутри
тестового процесса. Он возвращает реплики с таймкодами и ответ по схеме
ранжирования. Тест получает хайлайт, генерирует MP4, скачивает его по
подписанной ссылке и проверяет очистку файлов проекта.

```sh
(
  set -e
  unset DATABASE_URL S3_ENDPOINT_URL S3_PUBLIC_ENDPOINT_URL
  export APP_ENV=test GROQ_API_KEY=
  export APP_PORT=18081 WEB_PORT=18082 POSTGRES_PORT=55433 MINIO_PORT=19000 MINIO_CONSOLE_PORT=19001
  compose() {
    docker compose -p cliphunter-smoke --env-file .env.example -f infra/docker-compose.yml "$@"
  }
  trap 'compose down' EXIT
  compose up --build --wait
  compose stop worker
  compose exec -T api python - --with-groq-mock < backend/tests/integration/smoke_clips.py
)
```

## Запуск в production

`infra/docker-compose.production.yml` запускает миграции, API, worker
и nginx с клиентом в режиме `real`. PostgreSQL и закрытый бакет Cloudflare R2
предоставляются окружением. API и worker стартуют после применения миграций.
Nginx доступен на `127.0.0.1:8080`. Внешний адрес и TLS настраиваются
на сервере, который принимает входящий трафик. Все маршруты API, кроме health,
регистрации и входа, требуют аккаунт. Пользователь видит только свои проекты.
При доступе по HTTPS оставьте `SESSION_COOKIE_SECURE=true`. Если сайт открыт
по HTTP, задайте `false`, иначе браузер не отправит cookie сессии.

1. На сервере создайте `.env` по образцу `infra/production.env.example`.
   Укажите доступ к PostgreSQL, закрытому бакету R2 и Groq. Для подписи
   используйте S3 API endpoint этого же аккаунта R2.
2. Соберите и запустите стек из корня репозитория.

   ```sh
   docker compose --env-file .env -f infra/docker-compose.production.yml config --quiet
   docker compose --env-file .env -f infra/docker-compose.production.yml up --build --wait
   docker compose --env-file .env -f infra/docker-compose.production.yml ps -a
   curl --fail http://127.0.0.1:8080/api/v1/health
   ```

3. Проверьте на адресе развёртывания загрузку видео с речью, появление
   хайлайтов, нарезку, скачивание и удаление тестового проекта. Этот сценарий
   проверяет доступ к реальным Groq и R2. В CI конфигурация production
   проверяется с образцом окружения, а сквозной тест использует MinIO и мок Groq.

## Постоянные тома

`postgres_data` и `minio_data` сохраняют базу и объекты при пересоздании
контейнеров. Обычный `down` оставляет их на месте. Перед изменениями сохраняйте
резервную копию важных данных. Команда ниже намеренно удаляет **все локальные
данные базы и объектного хранилища**:

```sh
docker compose --env-file .env -f infra/docker-compose.yml down --volumes
```

Выполняйте её только тогда, когда действительно хотите удалить эти данные.

## Временное место для загрузок

API и worker хранят временные файлы в томах `api_tmp` и `worker_tmp`
(`/var/tmp/cliphunter` в контейнере), а не в слое контейнера. API принимает
загрузки в `UPLOAD_TEMP_DIR` (`/var/tmp/cliphunter/uploads`). Worker скачивает
видео по ссылке туда же целиком перед сохранением в хранилище, а для анализа
и нарезки читает оригинал по сети. Укажите достаточно места для лимита видео и числа
параллельных загрузок; резерв задаётся `UPLOAD_DISK_RESERVE_MB`. Временные файлы
удаляются после завершения запроса, оригиналы остаются в объектном хранилище.
Данные PostgreSQL и MinIO по-прежнему находятся в постоянных томах.
