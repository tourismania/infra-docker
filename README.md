# Infrastructure Docker

Docker Compose–инфраструктура для проекта **Tourismania** — единая точка деплоя всех сервисов на одном сервере. Контейнер nginx получает статический IP-адрес, чтобы основной nginx на хост-машине мог проксировать запросы в него. Репозиторий управляет только инфраструктурой; исходный код сервисов хранится в отдельных репозиториях и монтируется через переменные окружения.

**Primary language:** YAML / Shell (Makefile)  
**Key dependencies:** Docker, Docker Compose, nginx, PostgreSQL 17, Kafka 4.1.0 (KRaft), Go (Air в dev), Vue/Vite, Python 3.12 (python-telegram-bot)

## Пользователи и группы системы

`пользователь_разработчик` - для прямого подключения по ssh

`пользователь_гитхаб` - для реализации CD

`группа_для_работы_с_приложением_tourismania` - для возможности обновления файлов на сервере в папке приложения. Состоит из: `пользователь_разработчик`,
`пользователь_гитхаб`

---

## Build and Run

```bash
# Поднять все сервисы
make up
# или
docker compose up -d

# Поднять конкретный сервис
docker compose up -d nginx postgres

# Остановить всё
make down

# Пересобрать образы и перезапустить
make build   # down → build
make restart # down → up

# Посмотреть логи
docker compose logs -f [service]

# Полная очистка (включая volumes — деструктивно!)
make docker-down-clear

# Очистить неиспользуемые образы/контейнеры
make docker-clear
```

---

## Deployment

```bash
# Переключить инфраструктуру на тег
make deploy-infra TAG=v2.0.2

# Обновить frontend (web) до тега
make deploy-web-tag TAG=v1.5.0

# Обновить Go API до тега
make deploy-api-tag TAG=v3.1.0

# Пересобрать и перезапустить только бота анкеты
docker compose build telegram-bot
docker compose up -d --no-deps telegram-bot
```

---

## Telegram Bot

Бот реализует опросник для подбора туров и отправляет заполненную анкету в Telegram-группу администраторов.

### Настройка перед запуском

1. Указать токен и ID административного чата в корневом `.env` целевого окружения.

   ```env
   TELEGRAM_BOT_TOKEN=<токен от @BotFather>
   TELEGRAM_BOT_ADMIN_CHAT_ID=<chat_id группы/канала для получения анкет>
   TELEGRAM_BOT_ADMIN_THREAD_ID=
   ```

2. Для маршрутизации анкет в топик указать в `TELEGRAM_BOT_ADMIN_THREAD_ID` его действующий положительный целочисленный ID. Проверить, что административный чат является форумной супергруппой, топик в ней открыт и бот вправе туда писать. При пустой или отсутствующей переменной бот отправляет анкету в указанный чат без топика. Пробелы по краям значения удаляются. Некорректный ID завершает процесс с кодом `1` до polling, а в журнале указывается имя переменной.

3. Согласовать окно развёртывания, поскольку перезапуск прерывает незавершённые анкеты. Проверить Compose и пересоздать только сервис анкеты.

   ```bash
   docker compose config --quiet
   docker compose build telegram-bot
   docker compose up -d --no-deps telegram-bot
   docker compose logs --tail 50 telegram-bot
   ```

4. Заполнить тестовую анкету вымышленными данными. Убедиться, что вся анкета появилась в выбранном топике и в общем топике нет её копии. При ошибке отправки журнал показывает `chat_id`, `message_thread_id` и тип ошибки. Содержимое анкеты в этой записи отсутствует. Бот выполняет одну попытку отправки на настроенный адрес.

При неисправности остановить сервис командой `docker compose stop telegram-bot` и восстановить исправные версию и конфигурацию. Согласовать с оператором откат на версию без поддержки топиков или очистку переменной, поскольку это вернёт отправку без топика. До согласования держать сервис остановленным.

---

## X-Ray Proxy

Сервис `xray` запускает Xray-core клиент (VLESS+Reality), который создаёт HTTP-прокси внутри Docker-сети. Telegram-бот использует его для обхода ограничений при обращении к `api.telegram.org`.

Включается через переменную в `.env`:

```env
XRAY_HTTP_PROXY=http://xray:3128   # включить
XRAY_HTTP_PROXY=                   # отключить
```

Полная инструкция по настройке, конфигу сервера и отладке — в [`XRAY-CLIENT.md`](XRAY-CLIENT.md).

---

## Validation Gates

- [ ] Конфиги валидны (`docker compose config` без ошибок)
- [ ] Стек поднимается локально (`make up` без ошибок)
- [ ] Nginx корректно маршрутизирует запросы в обоих режимах (local / production)
- [ ] Секреты не попали в коммит
- [ ] Документация обновлена (CLAUDE.md, README.md при необходимости)

---

## Telegram-бот подписки

Сервис `telegram-subscription-bot` собирается из репозитория Go-бота по пути `TELEGRAM_BOT_PATH` из корневого `.env` и запускается с `BOT_MODE=subscription`. Исходники должны содержать Docker-стадии `local` и `production`. [Репозиторий бота](https://github.com/tourismania/telegram-bot) · [PR бота №2](https://github.com/tourismania/telegram-bot/pull/2)

Переменная `ENV` выбирает nginx-конфигурацию и Docker-стадию бота:

| ENV | Стадия бота | Содержимое |
| --- | --- | --- |
| `local` | `local` | Бот, SQL-пары, Makefile и CLI golang-migrate. |
| `production` | `production` | Бот и SQL-пары. Миграции применяются отдельным CLI. |

При пустом или отсутствующем `ENV` стадия бота — `production`.

1. Для каждого окружения выдайте отдельный токен бота, подготовьте служебную группу, канал и страницу оплаты. Добавьте бота в группу с правом отправки сообщений, фото и документов.
2. Скопируйте `services/telegram-subscription-bot/envs/.env.example` в `services/telegram-subscription-bot/envs/.env` и заполните настройки. `BOT_REVIEW_CHAT_ID` задаёт группу, необязательный `BOT_REVIEW_THREAD_ID` — её топик. Адрес Xray задаётся в Compose.
3. Создайте отдельную базу и роль `telegram_bot` по README бота. Для local укажите `ENV=local` в корневом `.env`.
4. Проверьте конфигурацию, соберите образ и примените миграции до запуска. PostgreSQL должен быть доступен по `BOT_DATABASE_URL`. `config --quiet` скрывает итоговую конфигурацию с подставленными секретами.

```sh
docker compose config --quiet
docker compose build telegram-subscription-bot
docker compose up -d postgres xray
docker compose run --rm --no-deps --entrypoint make telegram-subscription-bot migrate-up
docker compose up -d --no-build telegram-subscription-bot
docker compose logs --tail 50 telegram-subscription-bot
```

### Проверка и откат

Перед подтверждением заявки в служебном чате сверьте сумму, статус и идентификатор операции у платёжного провайдера. После подтверждения бот рассчитает срок и отправит дату окончания с кнопкой вступления в канал. После отклонения предложит прислать новый чек. Возвраты и отзыв доступа ведёт команда.

При `xray_unavailable` проверьте `docker compose ps xray` и `docker compose logs --tail 50 xray`. Оба бота используют Xray, поэтому проверку с его остановкой проводите в изолированном тестовом стеке.

Для отката остановите сервис командой `docker compose stop telegram-subscription-bot`, верните исходники бота к совместимой версии и пересоберите сервис с нужной стадией. Сохраните базу и очередь доставки.
