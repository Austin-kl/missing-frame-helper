from __future__ import annotations

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from app.config import Settings
from app.storage.sql_storage import SQLStorage
from app.services.notifications import NotificationService

REMINDERS = [
    ('7d', timedelta(days=7), 'за неделю'),
    ('3d', timedelta(days=3), 'за 3 дня'),
    ('1d', timedelta(days=1), 'за день'),
    ('1h', timedelta(hours=1), 'за час'),
]
WINDOW = timedelta(minutes=7)


def _parse_dt(value: str | None, tz_name: str) -> datetime | None:
    if not value:
        return None
    raw = str(value).strip().replace('Z', '+00:00')
    if not raw:
        return None
    try:
        dt = datetime.fromisoformat(raw)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=ZoneInfo(tz_name))
        return dt.astimezone(ZoneInfo(tz_name))
    except Exception:
        return None


def _participants(meeting) -> list[int]:
    ids=[]
    seen=set()
    for x in meeting.participants_json or []:
        tg = x.get('telegram_id') if isinstance(x, dict) else None
        if tg and int(tg) not in seen:
            seen.add(int(tg)); ids.append(int(tg))
    return ids


async def send_meeting_reminders(settings: Settings, storage: SQLStorage, notifier: NotificationService):
    tz_name = settings.TIMEZONE or 'Europe/Moscow'
    tz = ZoneInfo(tz_name)
    now = datetime.now(tz)
    meetings = await storage.list_open_meetings()
    sent=0
    for m in meetings:
        if str((m.raw_json or {}).get('status') or '').lower() == 'cancelled':
            continue
        start = _parse_dt(m.starts_at, tz_name)
        if not start:
            continue
        delta = start - now
        kind = (m.raw_json or {}).get('kind') or ('meeting' if m.location else 'call')
        for reminder_type, threshold, label in REMINDERS:
            if threshold - WINDOW <= delta <= threshold:
                for telegram_id in _participants(m):
                    if await storage.was_reminder_sent('meeting', str(m.bitrix_event_id), telegram_id, reminder_type, m.starts_at):
                        continue
                    await notifier.notify_meeting_reminder(telegram_id, kind, m.starts_at, m.description, m.location, label)
                    await storage.mark_reminder_sent('meeting', str(m.bitrix_event_id), telegram_id, reminder_type, {'starts_at': m.starts_at}, m.starts_at)
                    sent += 1
    return {'sent': sent}
