from __future__ import annotations

import secrets
import time
from datetime import datetime, timedelta, timezone
from typing import Any
from urllib.parse import urlencode

import httpx

from app.config import Settings
from app.storage.sql_storage import SQLStorage

GOOGLE_SCOPE = 'https://www.googleapis.com/auth/calendar.events'
GOOGLE_REMINDER_OVERRIDES = [
    {'method': 'popup', 'minutes': 7 * 24 * 60},
    {'method': 'popup', 'minutes': 3 * 24 * 60},
    {'method': 'popup', 'minutes': 24 * 60},
    {'method': 'popup', 'minutes': 60},
]
ICS_ALARMS = [
    ('-P7D', 'за неделю'),
    ('-P3D', 'за 3 дня'),
    ('-P1D', 'за день'),
    ('-PT1H', 'за час'),
]


def new_ics_token() -> str:
    return secrets.token_urlsafe(32)


def _parse_dt(value: str | None) -> datetime | None:
    if not value:
        return None
    raw = str(value).strip().replace('Z', '+00:00')
    if not raw:
        return None
    try:
        dt = datetime.fromisoformat(raw)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc)
    except Exception:
        return None


def _ics_dt(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).strftime('%Y%m%dT%H%M%SZ')


def _ics_escape(value: Any) -> str:
    text = str(value or '')
    return text.replace('\\', '\\\\').replace(';', '\\;').replace(',', '\\,').replace('\n', '\\n').replace('\r', '')


def _short_title(value: Any, fallback: str) -> str:
    text = ' '.join(str(value or '').replace('\r', ' ').replace('\n', ' ').split())
    if not text:
        text = fallback
    return text[:140]


def _participant_ids(meeting) -> tuple[set[int], set[int], list[str]]:
    bitrix_ids: set[int] = set()
    telegram_ids: set[int] = set()
    names: list[str] = []
    if meeting.organizer_bitrix_user_id:
        bitrix_ids.add(int(meeting.organizer_bitrix_user_id))
    for x in meeting.participants_json or []:
        if isinstance(x, dict):
            for key in ('id', 'bitrix_user_id'):
                if x.get(key):
                    try:
                        bitrix_ids.add(int(x[key]))
                    except Exception:
                        pass
            if x.get('telegram_id'):
                try:
                    telegram_ids.add(int(x['telegram_id']))
                except Exception:
                    pass
            name = x.get('name') or x.get('full_name') or x.get('username')
            if name and str(name) not in names:
                names.append(str(name))
        elif x:
            try:
                bitrix_ids.add(int(x))
            except Exception:
                pass
    return bitrix_ids, telegram_ids, names


def _task_user_ids(task) -> tuple[set[int], set[int]]:
    bitrix_ids: set[int] = set()
    telegram_ids: set[int] = set()
    for field in ('responsible_bitrix_user_id', 'created_by_bitrix_user_id'):
        value = getattr(task, field, None)
        if value:
            try:
                bitrix_ids.add(int(value))
            except Exception:
                pass
    if task.responsible_telegram_id:
        try:
            telegram_ids.add(int(task.responsible_telegram_id))
        except Exception:
            pass
    for collection in (task.accomplices_json or [], task.auditors_json or []):
        if not isinstance(collection, list):
            continue
        for x in collection:
            raw = x.get('id') if isinstance(x, dict) else x
            try:
                bitrix_ids.add(int(raw))
            except Exception:
                pass
    return bitrix_ids, telegram_ids


def _matches(selected_bitrix: set[int], selected_telegram: set[int], item_bitrix: set[int], item_telegram: set[int]) -> bool:
    if not selected_bitrix and not selected_telegram:
        return True
    return bool((selected_bitrix & item_bitrix) or (selected_telegram & item_telegram))


async def collect_calendar_items(storage: SQLStorage, sync: dict[str, Any]) -> list[dict[str, Any]]:
    selected_bitrix = {int(x) for x in sync.get('selected_bitrix_user_ids') or [] if x}
    selected_telegram = {int(x) for x in sync.get('selected_telegram_ids') or [] if x}
    items: list[dict[str, Any]] = []

    if sync.get('include_meetings', True):
        meetings = await storage.list_open_meetings()
        for m in meetings:
            raw = m.raw_json or {}
            if str(raw.get('status') or '').lower() == 'cancelled':
                continue
            bitrix_ids, telegram_ids, names = _participant_ids(m)
            if not _matches(selected_bitrix, selected_telegram, bitrix_ids, telegram_ids):
                continue
            start = _parse_dt(m.starts_at)
            if not start:
                continue
            end = _parse_dt(m.ends_at) or (start + timedelta(hours=1))
            kind = raw.get('kind') or ('meeting' if m.location else 'call')
            kind_label = 'Встреча' if kind == 'meeting' else 'Созвон'
            title = _short_title(m.description, m.title or kind_label)
            description = m.description or ''
            if names:
                description += '\n\nКто должен присутствовать: ' + ', '.join(names)
            items.append({
                'entity_type': 'meeting',
                'entity_id': str(m.bitrix_event_id),
                'title': title,
                'description': description,
                'location': m.location or m.meeting_link or '',
                'start': start,
                'end': end,
            })

    if sync.get('include_tasks', True):
        tasks = await storage.list_open_tasks()
        for t in tasks:
            bitrix_ids, telegram_ids = _task_user_ids(t)
            if not _matches(selected_bitrix, selected_telegram, bitrix_ids, telegram_ids):
                continue
            deadline = _parse_dt(t.deadline)
            if not deadline:
                continue
            items.append({
                'entity_type': 'task',
                'entity_id': str(t.bitrix_task_id),
                'title': _short_title(t.title, 'Задача'),
                'description': t.description or '',
                'location': '',
                'start': deadline,
                'end': deadline + timedelta(minutes=30),
            })
    items.sort(key=lambda x: x['start'])
    return items


async def build_ics(storage: SQLStorage, settings: Settings, sync: dict[str, Any]) -> str:
    items = await collect_calendar_items(storage, sync)
    now = _ics_dt(datetime.now(timezone.utc))
    lines = [
        'BEGIN:VCALENDAR',
        'VERSION:2.0',
        'PRODID:-//Missing Frame//Project Bot//RU',
        'CALSCALE:GREGORIAN',
        'METHOD:PUBLISH',
        'REFRESH-INTERVAL;VALUE=DURATION:PT5M',
        'X-PUBLISHED-TTL:PT5M',
        f'X-WR-CALNAME:{_ics_escape(sync.get("title") or "Missing Frame")}',
    ]
    for item in items:
        uid = f'{item["entity_type"]}-{item["entity_id"]}@missing-frame-bot'
        lines.extend([
            'BEGIN:VEVENT',
            f'UID:{_ics_escape(uid)}',
            f'DTSTAMP:{now}',
            f'DTSTART:{_ics_dt(item["start"])}',
            f'DTEND:{_ics_dt(item["end"])}',
            f'SUMMARY:{_ics_escape(item["title"])}',
            f'DESCRIPTION:{_ics_escape(item["description"])}',
            f'LOCATION:{_ics_escape(item["location"])}',
        ])
        for trigger, label in ICS_ALARMS:
            lines.extend([
                'BEGIN:VALARM',
                f'TRIGGER:{trigger}',
                'ACTION:DISPLAY',
                f'DESCRIPTION:{_ics_escape(item["title"])} — напоминание {label}',
                'END:VALARM',
            ])
        lines.append('END:VEVENT')
    lines.append('END:VCALENDAR')
    return '\r\n'.join(lines) + '\r\n'


def build_google_auth_url(settings: Settings, sync_id: int) -> str:
    query = urlencode({
        'client_id': settings.GOOGLE_CLIENT_ID,
        'redirect_uri': settings.GOOGLE_REDIRECT_URI,
        'response_type': 'code',
        'scope': GOOGLE_SCOPE,
        'access_type': 'offline',
        'prompt': 'consent',
        'state': str(sync_id),
        'include_granted_scopes': 'true',
    })
    return f'https://accounts.google.com/o/oauth2/v2/auth?{query}'


async def exchange_google_code(settings: Settings, code: str) -> dict[str, Any]:
    async with httpx.AsyncClient(timeout=20) as client:
        resp = await client.post('https://oauth2.googleapis.com/token', data={
            'code': code,
            'client_id': settings.GOOGLE_CLIENT_ID,
            'client_secret': settings.GOOGLE_CLIENT_SECRET,
            'redirect_uri': settings.GOOGLE_REDIRECT_URI,
            'grant_type': 'authorization_code',
        })
    resp.raise_for_status()
    data = resp.json()
    data['expires_at'] = int(time.time()) + int(data.get('expires_in') or 3600) - 60
    return data


async def _ensure_google_access_token(settings: Settings, storage: SQLStorage, sync: dict[str, Any]) -> str | None:
    tokens = dict(sync.get('google_tokens_json') or {})
    if not tokens:
        return None
    if tokens.get('access_token') and int(tokens.get('expires_at') or 0) > int(time.time()) + 60:
        return tokens['access_token']
    refresh_token = tokens.get('refresh_token')
    if not refresh_token:
        return tokens.get('access_token')
    async with httpx.AsyncClient(timeout=20) as client:
        resp = await client.post('https://oauth2.googleapis.com/token', data={
            'client_id': settings.GOOGLE_CLIENT_ID,
            'client_secret': settings.GOOGLE_CLIENT_SECRET,
            'refresh_token': refresh_token,
            'grant_type': 'refresh_token',
        })
    resp.raise_for_status()
    fresh = resp.json()
    tokens.update(fresh)
    tokens['refresh_token'] = refresh_token
    tokens['expires_at'] = int(time.time()) + int(fresh.get('expires_in') or 3600) - 60
    await storage.update_calendar_sync_tokens(int(sync['id']), tokens, status='connected')
    return tokens.get('access_token')


def _google_event_payload(item: dict[str, Any]) -> dict[str, Any]:
    return {
        'summary': item['title'],
        'description': item.get('description') or '',
        'location': item.get('location') or '',
        'start': {'dateTime': item['start'].isoformat()},
        'end': {'dateTime': item['end'].isoformat()},
        'reminders': {
            'useDefault': False,
            'overrides': GOOGLE_REMINDER_OVERRIDES,
        },
    }


async def _delete_google_provider_event(settings: Settings, storage: SQLStorage, sync: dict[str, Any], entity_type: str, entity_id: str) -> dict[str, Any] | None:
    provider_event_id = await storage.get_external_calendar_event_id(int(sync['id']), entity_type, entity_id)
    if not provider_event_id:
        return None
    token = await _ensure_google_access_token(settings, storage, sync)
    if not token:
        return None
    calendar_id = sync.get('google_calendar_id') or settings.GOOGLE_CALENDAR_DEFAULT_ID or 'primary'
    async with httpx.AsyncClient(timeout=20) as client:
        resp = await client.delete(
            f'https://www.googleapis.com/calendar/v3/calendars/{calendar_id}/events/{provider_event_id}',
            headers={'Authorization': f'Bearer {token}'},
        )
        if resp.status_code not in (200, 204, 404):
            resp.raise_for_status()
    await storage.delete_external_calendar_event_id(int(sync['id']), entity_type, entity_id)
    return {'ok': True, 'sync_id': sync.get('id'), 'deleted': provider_event_id}


async def _upsert_google_item(settings: Settings, storage: SQLStorage, sync: dict[str, Any], item: dict[str, Any], client: httpx.AsyncClient | None = None) -> dict[str, Any]:
    access_token = await _ensure_google_access_token(settings, storage, sync)
    if not access_token:
        return {'ok': False, 'sync_id': sync.get('id'), 'error': 'Google sync is not connected'}
    calendar_id = sync.get('google_calendar_id') or settings.GOOGLE_CALENDAR_DEFAULT_ID or 'primary'
    headers = {'Authorization': f'Bearer {access_token}', 'Content-Type': 'application/json'}
    payload = _google_event_payload(item)
    existing = await storage.get_external_calendar_event_id(int(sync['id']), item['entity_type'], item['entity_id'])
    owns_client = client is None
    if client is None:
        client = httpx.AsyncClient(timeout=25)
    try:
        if existing:
            url = f'https://www.googleapis.com/calendar/v3/calendars/{calendar_id}/events/{existing}'
            resp = await client.patch(url, headers=headers, json=payload)
            if resp.status_code != 404:
                resp.raise_for_status()
                return {'ok': True, 'sync_id': sync.get('id'), 'action': 'updated', 'event_id': existing}
            existing = None
        if not existing:
            url = f'https://www.googleapis.com/calendar/v3/calendars/{calendar_id}/events'
            resp = await client.post(url, headers=headers, json=payload)
            resp.raise_for_status()
            event_id = resp.json().get('id')
            if event_id:
                await storage.save_external_calendar_event_id(int(sync['id']), item['entity_type'], item['entity_id'], event_id)
            return {'ok': True, 'sync_id': sync.get('id'), 'action': 'created', 'event_id': event_id}
    finally:
        if owns_client:
            await client.aclose()


async def push_google_sync(settings: Settings, storage: SQLStorage, sync: dict[str, Any]) -> dict[str, Any]:
    access_token = await _ensure_google_access_token(settings, storage, sync)
    if not access_token:
        return {'ok': False, 'error': 'Google sync is not connected'}
    items = await collect_calendar_items(storage, sync)
    created = updated = failed = 0
    async with httpx.AsyncClient(timeout=25) as client:
        for item in items:
            try:
                res = await _upsert_google_item(settings, storage, sync, item, client)
                if res.get('action') == 'created':
                    created += 1
                elif res.get('action') == 'updated':
                    updated += 1
                else:
                    failed += 1
            except Exception:
                failed += 1
                raise
    await storage.mark_calendar_sync_synced(int(sync['id']))
    return {'ok': True, 'created': created, 'updated': updated, 'failed': failed, 'total': len(items)}


async def push_google_entity(settings: Settings, storage: SQLStorage, entity_type: str, entity_id: str) -> list[dict[str, Any]]:
    """Immediately write one task/meeting to every connected Google sync.

    Apple Calendar uses a subscription .ics feed: there is no server-side push API
    for the user's Apple Calendar. The feed is generated from current DB state, so
    the new item is available immediately at /api/calendar/apple/<token>.ics;
    the iPhone refresh interval is controlled by Apple.
    """
    target_id = str(entity_id)
    result: list[dict[str, Any]] = []
    for sync in await storage.list_calendar_syncs():
        if sync.get('provider') != 'google' or not sync.get('google_tokens_json'):
            continue
        try:
            items = await collect_calendar_items(storage, sync)
            item = next((x for x in items if x['entity_type'] == entity_type and str(x['entity_id']) == target_id), None)
            if item:
                result.append(await _upsert_google_item(settings, storage, sync, item))
            else:
                deleted = await _delete_google_provider_event(settings, storage, sync, entity_type, target_id)
                result.append(deleted or {'ok': True, 'sync_id': sync.get('id'), 'action': 'not_matched'})
        except Exception as exc:
            result.append({'ok': False, 'sync_id': sync.get('id'), 'error': f'{type(exc).__name__}: {exc}'})
    return result


async def push_all_google_syncs(settings: Settings, storage: SQLStorage) -> list[dict[str, Any]]:
    result=[]
    for sync in await storage.list_calendar_syncs():
        if sync.get('provider') == 'google' and sync.get('google_tokens_json'):
            try:
                result.append(await push_google_sync(settings, storage, sync))
            except Exception as exc:
                result.append({'ok': False, 'sync_id': sync.get('id'), 'error': f'{type(exc).__name__}: {exc}'})
    return result


async def delete_google_entity(settings: Settings, storage: SQLStorage, entity_type: str, entity_id: str) -> list[dict[str, Any]]:
    result=[]
    for sync in await storage.list_calendar_syncs():
        if sync.get('provider') != 'google' or not sync.get('google_tokens_json'):
            continue
        try:
            deleted = await _delete_google_provider_event(settings, storage, sync, entity_type, str(entity_id))
            if deleted:
                result.append(deleted)
        except Exception as exc:
            result.append({'ok': False, 'sync_id': sync.get('id'), 'error': f'{type(exc).__name__}: {exc}'})
    return result
