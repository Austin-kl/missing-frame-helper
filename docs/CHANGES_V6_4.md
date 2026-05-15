# v6.4 — DOCX file + dynamic passport form + team delete

## Fixed

1. Word passport is now sent to Telegram as an actual `.docx` file.
   - The bot no longer depends on a public Supabase Storage URL for user download.
   - Supabase upload remains optional backup only.
   - If the bucket does not exist or is private, the user flow still works.

2. Mini App passport form now supports dynamic rows.
   - Fields like project stages, approval stages, next steps and list blocks start with one row.
   - `Добавить пункт` creates the next numbered row.
   - DOCX output contains the same number of rows/items as the user added.

3. Team Mini App now has `Удалить сотрудника`.
   - Works both during initial team formation and team editing.
   - Duplicate employees are still deduplicated before save.

4. Role typo fixed everywhere visible.
   - Correct role: `режиссер`.
   - Old stored value is silently normalized for compatibility.

5. Database performance improved.
   - PgBouncer/Supabase prepared statement caches remain disabled.
   - App-side connection pooling restored for long-running bot processes.
   - This reduces multi-second delays caused by opening a new DB connection for every request.

## .env

No `.env` changes required. Copy your existing `.env` into this version.
