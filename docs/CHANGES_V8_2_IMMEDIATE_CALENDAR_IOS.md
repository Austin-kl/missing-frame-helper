# CHANGES V8.2 — Immediate calendar sync + iOS Mini App controls

## Calendar sync

- Google Calendar is no longer updated by a periodic 10-minute scheduler.
- New meetings/calls are pushed to connected Google Calendar syncs immediately after creation.
- New tasks are pushed to connected Google Calendar syncs immediately after creation.
- Apple Calendar remains subscription-based: there is no server-side push API for Apple Calendar subscriptions, but the `.ics` feed is generated from the current DB state and is immediately up to date after each create/cancel action.
- `.ics` now includes `REFRESH-INTERVAL` and `X-PUBLISHED-TTL` hints.
- Calendar events include VALARM reminders: 7 days, 3 days, 1 day, 1 hour.
- Google events include popup reminders: 7 days, 3 days, 1 day, 1 hour.

## Event titles

- Task calendar event title is now the actual task title.
- Meeting/call calendar event title is now the meeting/call description, with a fallback to the old title if description is empty.

## iOS Mini Apps

- Added iOS-safe styles for select/dropdown controls.
- Added custom visible checkboxes for Telegram iOS WebView.
- Added explicit dark colors for select options and datetime inputs.
- Updated Mini App cache-busting version to `v=8_2_ios`.
