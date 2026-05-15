from __future__ import annotations
import asyncio
from datetime import datetime, timedelta, timezone
from app.services.bitrix_client import BitrixClient, BitrixAuthError, BitrixAPIError
from app.config import Settings
from app.storage.sql_storage import SQLStorage
from app.utils import now_iso

class SyncService:
    def __init__(self, settings:Settings, storage:SQLStorage, bitrix:BitrixClient):
        self.settings=settings
        self.storage=storage
        self.bitrix=bitrix
        self._lock=asyncio.Lock()
        self._last_result=None

    @staticmethod
    def _short_error(exc: Exception) -> str:
        text = str(exc).replace('\n', ' ').replace('\r', ' ')
        return text[:350]

    async def full_sync(self):
        # Avoid overlapping Bitrix sync jobs. Concurrent syncs compete with Telegram
        # actions for DB connections and Bitrix API time.
        if self._lock.locked():
            return self._last_result or {'status':'sync_already_running'}

        async with self._lock:
            result = {'users': 0, 'projects': 0, 'tasks': 0, 'errors': {}}

            # Users. If user.get is forbidden / temporarily blocked, do not break the
            # whole bot. Existing employees remain in DB and Telegram keeps working.
            try:
                users=await self.bitrix.list_users()
                for u in users:
                    if u.telegram_id in self.settings.admin_ids:
                        u.bot_role='chief_admin'
                    await self.storage.upsert_user(u)
                result['users'] = len(users)
            except Exception as exc:
                result['errors']['users'] = self._short_error(exc)
                print(f'Bitrix users sync skipped: {type(exc).__name__}: {result["errors"]["users"]}')

            # Projects. Keep old cached projects if Bitrix is unavailable.
            try:
                projects=await self.bitrix.list_projects()
                for p in projects:
                    saved=await self.storage.upsert_project(p)
                    passport=await self.storage.get_passport(saved.bitrix_project_id)
                    if saved.passport_required and not passport and saved.responsible_bitrix_user_id:
                        deadline=(datetime.now(timezone.utc)+timedelta(hours=self.settings.PASSPORT_CREATION_DEADLINE_HOURS)).isoformat()
                        await self.storage.upsert_passport_assignment(saved, now_iso(), deadline)
                result['projects'] = len(projects)
            except Exception as exc:
                result['errors']['projects'] = self._short_error(exc)
                print(f'Bitrix projects sync skipped: {type(exc).__name__}: {result["errors"]["projects"]}')

            # Tasks. Keep old cached tasks if Bitrix is unavailable.
            try:
                tasks=await self.bitrix.list_tasks()
                for t in tasks:
                    await self.storage.upsert_task(t)
                result['tasks'] = len(tasks)
            except Exception as exc:
                result['errors']['tasks'] = self._short_error(exc)
                print(f'Bitrix tasks sync skipped: {type(exc).__name__}: {result["errors"]["tasks"]}')

            self._last_result=result
            return result
