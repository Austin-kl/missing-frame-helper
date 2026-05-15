# CHANGES V8.3 — iOS Mini App hard fix + immediate calendar reminders

## Immediate calendar sync

- New meetings/calls created through the bot are immediately pushed to every connected Google Calendar sync that matches the selected people.
- New project tasks created through the bot are immediately pushed to every connected Google Calendar sync that matches the selected people.
- Google Calendar events include popup reminders: 7 days, 3 days, 1 day, 1 hour.
- Apple Calendar uses a subscribed `.ics` feed. Apple does not expose a server-side push API for a subscribed calendar, so the bot cannot force iPhone Calendar to refresh instantly. The feed itself is updated immediately after DB changes and contains `REFRESH-INTERVAL` / `X-PUBLISHED-TTL` hints plus VALARM reminders.

## Reminder titles

- Task calendar events use the actual task title as `SUMMARY`.
- Meeting/call calendar events use the meeting/call description as `SUMMARY`, with fallback to `Встреча` / `Созвон`.
- Telegram meeting reminder text now starts with the meeting/call description instead of generic `созвон` / `встреча`.

## iOS Mini Apps

- Replaced fragile `fetch()` usage with `safeFetch()` that strips unsupported `cache` / `signal` options and falls back to `XMLHttpRequest` if Telegram iOS WebView throws `The string did not match the expected pattern`.
- Removed `URLSearchParams` from Mini Apps to avoid malformed query parsing crashes in Telegram iOS WebView.
- Reworked iOS `<select>` and checkbox rendering: native iOS appearance is restored inside `@supports (-webkit-touch-callout: none)`, so dropdowns and checkboxes are visible and tappable.
- Updated Mini App cache-busting URLs to `v=8_3_ios`.

## Scheduler hardening

- Default `BITRIX_SYNC_INTERVAL_MINUTES` changed from 1 to 10 to avoid overlapping full sync jobs.
- Full sync is now wrapped in a 180-second timeout.
