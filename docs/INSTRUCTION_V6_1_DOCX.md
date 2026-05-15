# Missing Frame Project Bot v6.1 DOCX

## 1. Что изменено в v6.1

- Passport PDF/CraftMyPDF временно отключен.
- Паспорт проекта генерируется в `.docx` через шаблон Word.
- В проекте сначала нужно сформировать команду.
- Только после сформированной команды появляется кнопка `Создать паспорт проекта`.
- После создания паспорта появляется кнопка `Скачать Word файл`.
- Оглавление Word-файла кликабельное: пункты ведут к соответствующим разделам.
- Проектные роли обновлены везде:
  - режиссер
  - сценарист
  - оператор
  - художник постановщик
  - ответственный за бэкстейджи
  - продюсер
  - дизайнер
  - ответственный за партнеров

## 2. Права доступа

### Обычный сотрудник
Может:
- открыть доступные ему проекты;
- открыть паспорт в режиме просмотра;
- скачать Word-файл паспорта, если он создан;
- смотреть свой профиль;
- смотреть свои задачи;
- писать еженедельный отчет.

Не может:
- формировать команду;
- создавать паспорт;
- обновлять паспорт;
- создавать задачи по проекту;
- назначать роли;
- смотреть админские отчеты.

### Ответственный за проект
Определяется по `responsible_bitrix_user_id` / владельцу проекта из Bitrix.

Может по своему проекту:
- сформировать / изменить команду;
- создать / обновить паспорт;
- создать задачу по проекту;
- скачать Word-файл;
- смотреть историю версий.

### Администратор
Роль хранится в базе бота, не в Bitrix.

Может:
- управлять командами;
- создавать и обновлять паспорта;
- создавать задачи;
- назначать роли;
- смотреть отчеты;
- использовать админские разделы.

## 3. Логика проекта

Когда проект появился из Bitrix:

```text
Проект открыт в боте
→ если команды нет: показывается только «Сформировать команду»
→ команда сохранена
→ появляется «Создать паспорт проекта»
→ паспорт создан
→ появляется «Открыть паспорт», «Обновить паспорт», «Скачать Word файл», «История версий»
```

## 4. Mini App «Сформировать команду»

Источник сотрудников: Bitrix users, синхронизированные в базу бота.

Поля участника:
- сотрудник;
- роль;
- комментарий / зона ответственности.

После сохранения:
- команда записывается в `project_team`;
- каждому участнику отправляется Telegram-уведомление;
- команда автоматически попадает в Word-паспорт.

## 5. Mini App «Создать / обновить паспорт»

Форма разбита на разделы паспорта:

1. Общая информация
2. Бриф / цели / контент
3. Команда / роли / KPI
4. Бюджет / смета / оплаты
5. Продакшн-план / ресурсы
6. Коммуникация / согласования / статусы
7. Риски / ограничения / решения
8. Deliverables / приемка / check-list
9. Контакты / следующие шаги / примечания

Команда не вводится вручную в паспорте. Она берется из `project_team`.

## 6. Word-шаблон

Основной шаблон:

```text
app/templates/missing_frame_project_passport_template.docx
```

Тестовый заполненный пример:

```text
samples/missing_frame_project_passport_sample_filled.docx
```

Генератор:

```text
app/services/docx_passport.py
app/services/document_service.py
```

При сохранении паспорта:

```text
Mini App fields_json
+ Bitrix project data
+ project_team
→ .docx
→ Supabase Storage или ./generated
```

## 7. Установка локально на Windows

### 7.1. Создать виртуальное окружение

```bat
py -3.12 -m venv venv
venv\Scripts\activate
python -m pip install --upgrade pip
pip install -r requirements.txt
```

### 7.2. Создать `.env`

Скопируйте:

```bat
copy .env.example .env
```

Заполните минимум:

```env
BOT_TOKEN=...
PUBLIC_BASE_URL=https://your-ngrok-url.ngrok-free.app
WEBHOOK_SECRET=mf_secret_12345
ADMIN_TELEGRAM_IDS=ваш_telegram_id
DATABASE_URL=sqlite+aiosqlite:///./data/bot.sqlite3
BITRIX_PORTAL_URL=https://your-company.bitrix24.ru
BITRIX_WEBHOOK_URL=https://your-company.bitrix24.ru/rest/15/WEBHOOK_CODE/
BITRIX_TELEGRAM_FIELD=UF_USR_TELEGRAM_USERNAME
```

### 7.3. Запустить сервер

```bat
uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```

### 7.4. Запустить ngrok

```bat
ngrok http 8000
```

Вставьте полученный HTTPS URL в `.env` как `PUBLIC_BASE_URL`, затем перезапустите сервер.

## 8. Supabase Storage для Word-файлов

Для локального теста Supabase Storage необязателен: Word-файлы будут лежать в `./generated`.

Для production заполните:

```env
SUPABASE_URL=https://PROJECT_REF.supabase.co
SUPABASE_SERVICE_ROLE_KEY=sb_secret_...
SUPABASE_STORAGE_BUCKET=mf-bot-files
SUPABASE_STORAGE_PUBLIC=true
```

В Supabase создайте bucket:

```text
mf-bot-files
```

Если bucket публичный, бот будет возвращать публичную ссылку на `.docx`.

## 9. Supabase / Postgres база

В Supabase используйте Transaction Pooler connection string:

```env
DATABASE_URL=postgresql+asyncpg://postgres.PROJECT_REF:PASSWORD@aws-...pooler.supabase.com:6543/postgres
```

Важно:
- использовать pooler, а не direct connection;
- заменить пароль;
- поставить `DB_DRIVER=postgres`.

Таблицы создаются при старте через SQLAlchemy metadata.

## 10. Bitrix

Webhook Bitrix должен иметь права:

- `user`
- `task`
- `socialnetwork`
- `sonet_group`
- `calendar`
- `disk`, если используются ссылки на диск.

В профиле каждого сотрудника должно быть поле:

```text
UF_USR_TELEGRAM_USERNAME
```

Значение без `@`, например:

```text
AustinBluethy
```

Бот связывает Telegram и Bitrix автоматически при `/start`.

## 11. Тестовый сценарий

1. Запустить backend.
2. Открыть Telegram-бота.
3. Написать `/start`.
4. Открыть `Проекты`.
5. Выбрать проект.
6. Нажать `Сформировать команду`.
7. Выбрать сотрудников и роли.
8. Сохранить команду.
9. Снова открыть проект.
10. Нажать `Создать паспорт проекта`.
11. Заполнить Mini App.
12. Сохранить.
13. Нажать `Скачать Word файл`.
14. Открыть `.docx` и проверить кликабельное оглавление.

## 12. Production-хостинг

Можно хостить на VPS / Render / Railway / Yandex Cloud / Timeweb Cloud.

Команда запуска:

```bash
uvicorn app.main:app --host 0.0.0.0 --port 8000
```

Для production обязательно:
- постоянный HTTPS домен;
- production `PUBLIC_BASE_URL`;
- production база Postgres;
- секреты только в переменных окружения;
- перевыпустить Telegram token и Bitrix webhook, если они попадали в скрины или чат.

## 13. Проверка безопасности

Backend дополнительно проверяет права на API-уровне:

- `/api/projects/{id}/team` доступен только админам и ответственному за проект;
- `/api/projects/{id}/passport` доступен только админам и ответственному за проект;
- `/api/projects/{id}/tasks` доступен только админам и ответственному за проект;
- `/api/admin/roles` доступен только админам;
- режим `view` в Mini App не дает редактировать поля.

Даже если сотрудник вручную откроет edit URL, сервер вернет `403`.
