# Production-домен getCareer

23 ноября 2026 подключён https://getcareer.app. В интерфейсе и заголовке вкладки
название пишется `getCareer`. Регистрация и DNS находятся в
Cloudflare; приложение, PostgreSQL и приватные файлы остаются на существующем
EC2 `i-030fa1abecd9da0ac` в eu-north-1. Данные повторно не переносились.

CloudFormation stack `qa-job-searcher-domain` закрепил Elastic IP `13.51.39.52`.
Он заменил прежний динамический IPv4, дополнительный постоянно занятый IPv4
не создавался. DNS A-записи apex, www и api указывают на него и проксируются
Cloudflare. Режим SSL/TLS — Full (strict), origin использует Caddy с управляемыми
публично доверенными сертификатами и автоматическим продлением. Сертификаты и
приватные ключи остаются на зашифрованном EBS, вне Git и CI.

AWS Security Group допускает 80/443 только из 15 официальных IPv4-диапазонов
Cloudflare, проверенных 23 ноября 2026: https://www.cloudflare.com/ips-v4/.
SSH, Docker API, порт приложения 8000 и PostgreSQL не открыты извне. В конфигурации
production API принимает соединения через Unix-сокет, управление сервером идёт через SSM.
При изменении списка адресов Cloudflare обновлять `domain.json`.

Основной сайт использует same-origin `/api`. Cookies не расширены на поддомены,
CORS для внешних origins не включён. www перенаправляется на основной домен.
По подтверждённому выбору пользователя `api.getcareer.app` существует в DNS, но
возвращает 404 для всех путей и не проксирует запросы к приложению.

Снаружи доступны интерфейс/статические файлы, GET `/api/session`, POST `/api/login`,
обработчики принятия приглашения и восстановления по действительному одноразовому
токену. Последние сохраняют проверки Origin и срока/назначения токена. Публичный
session endpoint нужен для первоначального отображения входа и не выдаёт личные
данные без сессии. Все пользовательские API требуют серверную авторизацию,
изменения также CSRF, административные действия — права администратора.

Приложение отдаёт HTML с `Cache-Control: no-store, no-transform`, чтобы прокси
сохранял исходную страницу без вставки скрипта аналитики. CSP допускает скрипты
только с основного домена. Проверять ответ Cloudflare с заголовками браузера.
[Cloudflare Web Analytics](https://developers.cloudflare.com/web-analytics/get-started/)

Caddy закрывает `/health/*`, `/docs`, `/redoc`, `/openapi.json`, `/metrics`, `/debug`,
`/.env`, `/.git*` и начальный `/api/setup`. Swagger/OpenAPI дополнительно выключены
в приложении. Health остаётся доступным только внутри сервера для Docker/CD.
Проверка `ci/verify_public.py` прошла для 24 адресов: 200 у интерфейса/session,
401 у защищённых данных без сессии, 404 у служебных и всех проверенных api-путей.
Это конкретная проверка доступа, не гарантия отсутствия всех уязвимостей.

Первые проверки readiness после переноса корректно получили 503 при maintenance.
Отдельно выявлены обрывы тяжёлого Python health process по прежнему timeout 7s.
Production override сохраняет реальные проверки схемы БД/heartbeat, увеличивает
таймаут до 30s и интервал до 60s, чтобы сами проверки не расходовали CPU постоянно.
Это не выключение healthchecks и не переход на более дорогой EC2.

Все шесть служб получили healthy после проверки нового HTTPS.
Ngrok остановлен и отключён в systemd после этих проверок; прежний tunnel больше не используется.
Исходящий трафик Security Group ограничен TCP 80/443 для внешних источников,
AWS и обновлений; прежнее разрешение всех протоколов удалено. История прежнего переноса сохранена в aws-migration-status.md; её старые
адреса относятся к проверкам 21 ноября, текущий адрес указан в этом документе.
Автоматическая доставка описана в [cicd.md](cicd.md).

## Аутентификация origin и адрес клиента

Caddy требует клиентский сертификат выделенной CA зоны Cloudflare для `getcareer.app`,
`www.getcareer.app` и `api.getcareer.app`. У запроса по TLS `Host` должен совпадать с
SNI. Для основного сайта Caddy устанавливает внутренний заголовок
`X-GetCareer-Client-IP` по `CF-Connecting-IP`. API принимает его только на Unix-сокете
и отклоняет запросы аутентификации без одного корректного IP. В обычном локальном
режиме по TCP API использует адрес соединения. Uvicorn не доверяет forwarded-заголовкам.
В журналы Caddy не попадают заголовки запросов, включая адрес клиента, cookie и CSRF.
Поток `text/event-stream` отдаёт события сразу и освобождает слот при закрытии соединения.
[Требования Cloudflare к заголовку](https://developers.cloudflare.com/fundamentals/reference/http-headers/#trust-visitor-ip-headers)

До первого production-релиза с этим Caddyfile администратор зоны выполняет подготовку:

1. Создаёт выделенную CA и клиентский сертификат для Authenticated Origin Pulls зоны.
   Загружает в Cloudflare клиентский сертификат и его ключ, включает AOP на уровне зоны.
   Режим Full (strict) сохраняется. Общий клиентский сертификат Cloudflare здесь не подходит.
   [Настройка AOP зоны](https://developers.cloudflare.com/ssl/origin-configuration/authenticated-origin-pull/set-up/zone-level/)
2. Устанавливает на origin только публичный сертификат выделенной CA
   в `/etc/caddy/getcareer-origin-ca.pem` с владельцем `root:caddy` и правами `0640`.
   Ключи хранятся вне репозитория и артефактов CI. Caddy должен поддерживать
   `client_auth` и `trust_pool file`. [Конфигурация TLS Caddy](https://caddyserver.com/docs/caddyfile/directives/tls#client_auth)
3. Создаёт `/var/lib/getcareer-proxy` командой
   `install -d -o 10001 -g caddy -m 0750 /var/lib/getcareer-proxy`.
   AWS Compose монтирует эту папку только в API. Uvicorn создаёт в ней `api.sock`.
   Caddy получает доступ к сокету как группа `caddy`. Папка сохраняется после
   пересоздания контейнера и перезагрузки хоста, при запуске API создаёт сокет заново.
4. Устанавливает на origin проверенные в CI версии `ci/deploy.py` и
   `ci/image_identity.py` по [инструкции доставки](cicd.md#доставка).
5. Устанавливает переменную GitHub `GETCAREER_ORIGIN_CUTOVER_READY=true` после всех
   проверок выше и запускает workflow `CI` для `master` вручную. С переменной в
   состоянии по умолчанию GitHub выполняет проверки и собирает артефакт.
   `caddy validate` до переключения конфигурации проверит
   доступность CA. Compose проверит наличие папки. После внутреннего healthcheck по
   сокету CD перезагружает Caddy и проверяет `/api/session` через Cloudflare до фиксации
   релиза. Если HTTPS не готов, CD применяет штатный откат при совместимой схеме БД.
   После выкладки проверяется штатный вход в пилотный аккаунт через домен.
   Локальная проверка использует отдельную тестовую CA и синтетические адреса.

На пустой установке администратор сначала создаёт запись владельца командой
`qa-job-import bootstrap` по инструкции развёртывания, затем задаёт первый пароль
из приватного интерактивного SSM-сеанса. При запущенном API и готовой базе
команда ниже работает через приватный сокет, а Caddy продолжает закрывать `/api/setup`.

```bash
dc exec api python -c '
import os
import sys
from getpass import getpass
from pathlib import Path
from urllib.parse import urlsplit

import httpx

if not sys.stdin.isatty():
    raise SystemExit("Interactive terminal required")
origin = os.environ["WEB_ORIGINS"].split(",")[0].strip()
token = (Path(os.environ["WEB_DATA_DIR"]) / "setup-token").read_text().strip()
password = getpass("Owner password: ")
if password != getpass("Repeat password: "):
    raise SystemExit("Passwords differ")
transport = httpx.HTTPTransport(uds=os.environ["WEB_UNIX_SOCKET"], trust_env=False)
with httpx.Client(transport=transport, base_url="http://" + urlsplit(origin).netloc) as client:
    response = client.post(
        "/api/setup", headers={"Origin": origin, "X-GetCareer-Client-IP": "127.0.0.1"},
        json={"token": token, "password": password},
    )
if response.status_code != 200:
    raise SystemExit(f"Owner setup failed (HTTP {response.status_code})")
print("Owner password set")'
```

Для восстановленного владельца сохраняется существующий пароль.

При откате использовать Caddyfile, AWS Compose и образ одного предыдущего релиза.
Клиентский сертификат зоны можно сохранить при откате на прежний Caddyfile. Для
ротации сначала добавить новый публичный сертификат CA рядом со старым в trust pool,
после переключения сертификата зоны и проверки HTTPS удалить прежний сертификат CA.
