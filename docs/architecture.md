# Архитектура

Один Docker-хост, домен `sd5th.me`, один проект Compose. Корневой `compose.yaml` задаёт имя `sd5th-me`, сеть `sd5th-me` и подключает compose-файлы модулей. Makefile запускает `docker compose` с `--project-directory` на корень, поэтому корневой `.env` подставляется во все включённые файлы.

У сервисов `restart: unless-stopped`. После перезагрузки хоста контейнеры, которые уже были запущены, поднимаются сами. `make down` удаляет контейнеры и сеть, каталог `data/` остаётся.

## Доступ к VPS

- `admin` — вход по SSH своим ключом (`ADMIN_SSH_PUBLIC_KEY`), пароль sudo хранится в `ADMIN_PASSWORD` в Infisical. Переключиться на deploy можно руками: `sudo -iu deploy`.
- `deploy` — владелец каталога приложения, в группе `docker`. Ключа входа нет, по SSH не заходит.
- `ansible-worker` — учётка для ansible после bootstrap (`ANSIBLE_WORKER_SSH_PUBLIC_KEY`). Вход по ключу, sudo только от имени `deploy` без пароля. `deploy-*.yml` (общие переменные в `playbooks/vars/deploy.yml`) подключаются под ней и выполняют задачи от `deploy`.

Bootstrap заходит под root по паролю. После него вход под root по паролю отключён.

## Файлы

```
compose.yaml                 имя проекта, сеть, include модулей
Makefile                     запуск из корня

core/.env                    значения, не коммитится
core/.env.example            несекретные значения и FROM_INFISICAL вместо секретов

modules/<module-name>/
  compose.yaml               сервис модуля
  site.Caddyfile             маршруты, если модуль опубликован
  ...                        остальные файлы модуля

data/<module-name>/          данные модуля, не коммитятся
```

## Модуль

Модуль — один сервис. Каталог `modules/<module-name>/`. Имя каталога — имя сервиса и контейнера.

Обычный `compose.yaml`: образ, `container_name` равный имени каталога, `restart: unless-stopped`, сеть `sd5th-me`, `environment` из корневого `.env` в именах, которые ждёт образ, том `../../data/<module-name>` на каталог данных образа. Объявление сети лежит только в корневом `compose.yaml`. Портов хоста у модуля обычно нет. Остальное пишется в конце его `compose.yaml`.

`site.Caddyfile` в каталоге модуля — его маршруты внутри HTTPS-сайта gateway: матчер и `handle` своего хоста. Без этого файла контейнер работает, своего маршрута на gateway нет.

Новый модуль — каталог в `modules/` и строка в `include` корневого `compose.yaml`.

## Изоляция

Сервисы видят друг друга по имени.

В compose модулей нет `ports`, `network_mode: host`, `privileged`, `pid: host`, сокета Docker и доступа к каталогам кроме `data/<module-name>`. 
Исключения:
| Модуль | Дополнительные права |
|---|---|
| gateway | порты хоста 80, 443, 443/udp; каталог `modules/` только на чтение |
| maddy | порт хоста 993; сертификаты gateway (`data/gateway`) только на чтение |

## Переменные

Все значения — в `core/.env`. `core/.env.example` — шаблон с несекретными значениями (`PUID`, `PGID`) и `FROM_INFISICAL` вместо секретов. `deploy-start` копирует шаблон в `.env` и подставляет секреты из Infisical (`app_secrets` в `deploy/playbooks/vars/deploy.yml`). Новый секрет добавляется в шаблон, в `app_secrets` и в список `placeholders` в `prepare-infisical.yml`.

Общие ключи: `PUID`, `PGID`.

Ключ модуля начинается с его имени: `GATEWAY_ACME_EMAIL`, не `ACME_EMAIL`. В `environment` он подставляется в имя, которое ждёт образ. Так два модуля не пишут в `.env` один и тот же ключ.

## Gateway

Каталог `modules/gateway/`. Образ собирается из `Dockerfile`: `caddy:2` с модулем `github.com/caddy-dns/acmedns`. Два сертификата: на `sd5th.me` и `*.sd5th.me`. Для wildcard нужен DNS-01, провайдер acme-dns.

Контейнер стартует от root. `entrypoint.sh` создаёт `/data` и `/config`, отдаёт их `${PUID}:${PGID}` и через `setpriv` запускает Caddy от этого пользователя. На бинарнике `cap_net_bind_service`, поэтому 80 и 443 слушаются от него же.

Плейсхолдер `{$ACME_EMAIL}` Caddy читает из окружения процесса. Compose подставляет из корневого `.env`.

Клиент доходит по HTTPS только до gateway. Дальше, до модуля, трафик идёт по HTTP.

`Caddyfile` импортирует `/srv/modules/*/site.Caddyfile` внутри блока `https://`. Файл gateway называется `Caddyfile` и в маску не входит. Блоки `handle` взаимоисключающие, срабатывает первый совпавший, поэтому маршрут модуля перекрывает `@unknown`. Маска раскрывается при загрузке конфига. Пустая маска не мешает: gateway стартует и без единого `site.Caddyfile`.

`http://sd5th.me` и `http://*.sd5th.me` отвечают 301 на `https://{host}{uri}`. Хост сохраняется.

На HTTPS хост, который не `sd5th.me` и не попал в `handle` модуля, получает 302 на `https://sd5th.me` с тем же путём. Код временный: постоянный редирект браузер запомнит, и это имя потом нельзя отдать новому модулю. Имя вне `sd5th.me` и `*.sd5th.me` эти блоки не обслуживают.

`Caddyfile` и `site.Caddyfile` смонтированы томами. `make up` пересобирает образ, если изменился контекст сборки gateway, и пересоздаёт контейнер, когда изменились образ или его compose. Правка смонтированных файлов контейнер не пересоздаёт — новый или изменённый маршрут подхватывается перезапуском `gateway`.

`Caddyfile` gateway объявляет snippet `(protected)` с `basic_auth`. Логин и хэш пароля берутся из `SITE_AUTH_USER` и `SITE_AUTH_PASSWORD_HASH` (секреты Infisical). Хэш создаётся командой `caddy hash-password`. Закрытый модуль подключает его через `import protected` внутри своего `handle`. Общий логин и пароль покрывают все закрытые части сайта, включая `/?admin` у SnappyMail. Публичные модули (например, stub) snippet не подключают.

## Stub

Каталог `modules/stub/`, образ `caddy:2`. Слушает HTTP на порту 80 внутри сети, портов хоста нет. Страница лежит в файлах модуля, каталога `data/stub` нет.

`stub.Caddyfile` — конфиг самого контейнера, в маску `site.Caddyfile` не входит. Файл из `/srv` отдаётся как есть, остальные пути — `index.html`.

`site.Caddyfile` забирает хост `sd5th.me` и проксирует его на `stub:80`.

## SnappyMail

Каталог `modules/snappymail/`, образ `djmaze/snappymail`. Веб-клиент почты на порту 8888 внутри сети, портов хоста нет. Данные (настройки, admin-пароль в `_data_/_default_/admin_password.txt`) лежат в `$DATA_DIR/snappymail` и монтируются в `/var/lib/snappymail`. `DATA_DIR` задаётся в `core/.env` (по умолчанию `../../data`, путь относительно compose-файла модуля).

`site.Caddyfile` забирает хост `mail.sd5th.me` и делает `import protected` перед проксированием на `snappymail:8888`. Сертификат берётся из wildcard `*.sd5th.me`. Для чтения почты SnappyMail подключается к внешнему или внутреннему IMAP-серверу; почту сам он не хранит.

## Maddy

Каталог `modules/maddy/`, образ `foxcpp/maddy`. Модуль хранит локальный ящик `me@sd5th.me` и предоставляет только защищенный IMAPS на `993/tcp`. SMTP и STARTTLS IMAP на 143 не запускаются и не публикуются.

Для TLS модуль использует уже выпущенный сертификат gateway для `sd5th.me`, смонтированный из `data/gateway` только на чтение.

В `entrypoint.sh` модуль идемпотентно создаёт credentials и IMAP-аккаунт `me@sd5th.me` при старте. Пароль берётся из секрета `MADDY_ME_PASSWORD`.

Маршрута в `site.Caddyfile` у модуля нет, потому что IMAP работает напрямую, без HTTP-proxy через gateway.
