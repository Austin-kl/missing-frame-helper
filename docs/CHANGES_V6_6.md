# v6.6 — startup / DB stability fix

Функционал бота не менялся. Исправлен слой запуска и подключения к БД.

## Что исправлено

1. Бот больше не должен падать на старте из-за нестабильного подключения к Supabase pooler.
2. `.env` менять не нужно: код сам приводит `postgresql://` к `postgresql+asyncpg://`.
3. Для Supabase Transaction Pooler теперь используется цепочка fallback-подключений:
   - сначала пробуется Session Pooler на порту `5432` с теми же данными;
   - затем исходный URL с отключенными prepared statement cache;
   - затем безопасный режим `NullPool`.
4. Ошибки Telegram `setWebhook` больше не валят весь backend. Ошибка печатается в консоль.
5. Первичная синхронизация Bitrix запускается в фоне, поэтому backend стартует быстрее и не падает из-за временной ошибки Bitrix.

## Что не менялось

- роли;
- права доступа;
- проекты;
- встречи / созвоны;
- mini app;
- генерация DOCX;
- отправка Word-файла;
- структура `.env`.

## Как запускать

1. Скопируйте старый `.env` в корень новой папки.
2. Запустите:

```bat
venv\Scripts\activate
pip install -r requirements.txt
python -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

Если в консоли появится `DB connection fallback selected`, это нормально: бот сам выбрал рабочий режим подключения.
