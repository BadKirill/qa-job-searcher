# Объединение обновлений зависимостей

24 ноября 2026. По запросу владельца изменения всех 12 открытых PR собраны
в ветку `codex/consolidate-open-prs`. Исходные коммиты сохранены merge-коммитами;
каждый исходный head является предком итоговой ветки. Закрытие заменённых PR
выполняется после успешного обязательного CI общего PR.

| Исходные PR | Изменения |
| --- | --- |
| #4 | @eslint/js 10.0.1 |
| #5, #7, #9 | Расширенные допустимые major-версии pypdf, MCP и ReportLab legacy |
| #10, #19 | Node typings 26.6.6 в обоих frontend |
| #16, #17, #18 | Те же допустимые major-версии для платформы |
| #25 | Vite 8.3.8, React plugin 6.3.0, Vitest/coverage 5.1.1 |
| #26 | React/React DOM 19.3.1, Playwright 1.65.1, testing-library и React typings |
| #27 | Ruff 0.17.6, pytest 9.2.0 для CI; SQLAlchemy 2.1.9, psycopg 3.3.9, Alembic 1.20.1 |

Конфликты деклараций разрешены сохранением изменений каждого PR. Оба npm lock-файла
пересобраны по совокупным версиям, после чего выполнена чистая установка `npm ci`.
Python locks синхронизированы с изменёнными декларациями и содержат SHA-256 hashes.
Без этой синхронизации установка через lock продолжала бы использовать прежние
SQLAlchemy/psycopg/Alembic и инструменты CI, несмотря на обновлённые декларации.

Расширение диапазона MCP/ReportLab/pypdf само по себе не обновляет закреплённую
runtime-версию. Совместимые существующие pins сохраняются; переход на следующий
major требует отдельного изменения lock и его проверки.

Команды синхронизации Python locks:

```sh
uv pip compile multiuser/pyproject.toml --extra dev --python-version 3.12 --generate-hashes --no-annotate --no-header --output-file multiuser/requirements.lock
uv pip compile ci/requirements.in --python-version 3.12 --generate-hashes --no-annotate --no-header --output-file ci/requirements.lock
```

Общий PR проходит прежний обязательный CI: отдельные полные quality gate обеих
версий, реальные PostgreSQL/API/browser E2E, Docker recovery rehearsal, CodeQL,
dependency/secret/IaC/image scans и проверки документов в ARM64 runtime.
Пороги 90% строк и 90% ветвлений, ноль skipped/flaky и запрет test retries сохранены.
Обновления остаются в PR; эта операция не сливает их в master.

## Обновления 7 декабря 2026

| Исходный PR | Изменения |
| --- | --- |
| #46 | pdfplumber 0.11.11 и требуемый pypdfium2 5.15.2 в обоих приложениях |
| #58 | Исправление безопасности minimatch 11.0.10 для инструментов CI |
| #63 | Новые закреплённые SHA для Setup Node, CodeQL и Configure AWS Credentials |
| #64 | Vite 8.4.1, React plugin 6.3.1, Vitest и coverage 5.1.2 |
| #65 | Playwright 1.65.2, user-event 14.6.14, Node typings 26.6.11, React typings 19.3.3, ESLint 10.16.0 и typescript-eslint 8.74.0 |

Итоговая ветка сохраняет историю пяти исходных PR. Для pdfplumber 0.11.11
синхронизированы оба Python lock-файла. Версия pypdfium2 5.15.2 использует
опубликованный wheel для musllinux aarch64 в ARM64-образе. Параметры OIDC,
сборки, проверок и выката проверяются действующим CI.

## Обновления 19 декабря 2026

| Исходные PR | Изменения |
| --- | --- |
| #78, #80 | Vite 8.4.2, Playwright 1.66.0, user-event 14.6.15 и Node typings 26.6.12 в обоих frontend. TypeScript ESLint 8.75.0 в CI. |
| #79 | Новые закреплённые SHA для CodeQL init и analyze. |
| #81 | Ruff 0.17.7 в CI, SQLAlchemy 2.1.10 и psycopg 3.3.10 в платформе. |
| #82, #83 | Диапазон cryptography `>=50,<52` в обоих приложениях. |

CI и runtime устанавливают зависимости из lock-файлов. В обоих Python locks
cryptography закреплена на 50.0.0. Переход на major 51 требует отдельной проверки.

## Проверка зависимостей 23 декабря 2026

Для обеих версий приложения минимальная версия pypdf поднята до 7.2.0.
В ней исправлен [расход памяти при разборе CMap](https://github.com/advisories/GHSA-vxwm-8m4v-3m2w).
Тесты создают PDF с JavaScript через `add_open_action` и проверяют отказ до рендеринга.
В двух интерфейсах обновлена тестовая зависимость
[parse5 до 8.1.1](https://github.com/advisories/GHSA-wp8c-jm64-5g84) вместе с entities.

До выхода исправленного релиза обе версии собирают Pillow 13.1.0.dev0 из
[подписанного коммита разработчиков](https://github.com/python-pillow/Pillow/commit/f1d7ae17507a9131ee5f7599dd045a6ef4d40e08).
Он исправляет [ошибку в ImageMath](https://github.com/python-pillow/Pillow/security/advisories/GHSA-rr9w-vmjp-9cg9).
Зависимость в pyproject.toml и requirements.lock указывает на архив этого коммита
с фиксированным SHA-256. Это промежуточная версия со всеми изменениями в этой
ревизии. Для локальной установки нужны компилятор C, заголовки Python, libjpeg
и zlib той же архитектуры, что и Python. В рабочем образе сборка зависимостей
проходит на отдельном этапе.

После публикации исправленной версии на PyPI нужно заменить обе ссылки на релиз,
обновить хеши и вернуть аудит всех пакетов также через PyPI. Проверку источника
промежуточной версии можно будет удалить. Проверки деления и остатка от деления
на нижней границе int32, обработку PDF и проверку образа нужно сохранить.
