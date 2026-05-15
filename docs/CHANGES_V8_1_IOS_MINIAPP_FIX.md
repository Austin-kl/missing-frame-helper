# V8.1 — iPhone Mini App compatibility fix

## Причина ошибки

На iPhone Telegram Mini App мог падать на сетевых запросах с сообщением:

```text
The string did not match the expected pattern.
```

Наиболее вероятная причина — WebKit/WKWebView некорректно обрабатывал `fetch()` с относительным URL и параметром `cache: 'no-store'` внутри Telegram Mini App.

## Что исправлено

- Во все статические Mini App добавлен `safeFetch()`.
- `safeFetch()`:
  - удаляет `cache` из options перед вызовом нативного `fetch()`;
  - переводит относительные `/api/...` URL в абсолютные URL текущего домена;
  - добавляет `_ts=<timestamp>` к GET/HEAD-запросам вместо `cache: 'no-store'`.
- Добавлен безопасный `queryParam()` на случай проблем с `URLSearchParams`.
- Добавлен `tgUserId()` для аккуратного получения Telegram ID из Mini App.

## Какие экраны затронуты

- `meetings.html`
- `my_meetings.html`
- `meeting_create.html`
- `calendar_sync.html`
- `my_tasks.html`
- `task_create.html`
- `report.html`
- `reports_admin.html`
- `passport.html`
- `team.html`
- `team_v79.html`
- `responsible.html`
- `role_admin.html`

## Проверка

```bash
python3 -m compileall -q app
```

Дополнительно HTML-скрипты проверены через `node --check` после извлечения inline `<script>`.
