from __future__ import annotations
from aiogram import Bot
from app.config import Settings
from app.storage.sql_storage import SQLStorage
from app.utils import format_datetime_human

class NotificationService:
    def __init__(self, settings:Settings, storage:SQLStorage, bot:Bot): self.settings=settings; self.storage=storage; self.bot=bot
    async def safe_send(self, telegram_id:int|None, text:str, reply_markup=None):
        if not telegram_id: return
        try: await self.bot.send_message(telegram_id, text, reply_markup=reply_markup)
        except Exception: pass
    async def notify_team_member(self, telegram_id:int|None, project_name:str, role:str, responsible:str|None, comment:str|None):
        await self.safe_send(telegram_id, f'Тебя добавили в команду проекта.\n\nПроект: {project_name}\nРоль: {role}\nОтветственный: {responsible or "-"}\nКомментарий: {comment or "-"}')
    async def notify_team_member_removed(self, telegram_id:int|None, project_name:str, role:str|None, changed_by:str|None):
        await self.safe_send(telegram_id, f'Тебя удалили из команды проекта.\n\nПроект: {project_name}\nБывшая роль: {role or "-"}\nИзменил: {changed_by or "-"}')
    async def notify_task_created(self, telegram_id:int|None, project_name:str, title:str, deadline:str|None):
        await self.safe_send(telegram_id, f'Тебе назначили задачу.\n\nПроект: {project_name}\nЗадача: {title}\nДедлайн: {format_datetime_human(deadline) if deadline else "-"}')
    async def notify_project_responsible(self, telegram_id:int|None, project_name:str, assigned_by:str|None, comment:str|None=None):
        await self.safe_send(telegram_id, f'Тебя назначили ответственным за проект.\n\nПроект: {project_name}\nНазначил: {assigned_by or "-"}\nКомментарий: {comment or "-"}')
    async def notify_meeting_created(self, telegram_id:int|None, project_name:str, kind:str, starts_at:str, description:str, location:str|None=None):
        title = 'Встреча' if kind == 'meeting' else 'Созвон'
        place = f'\nМесто: {location}' if kind == 'meeting' and location else ''
        await self.safe_send(telegram_id, f'Назначен {title.lower()}.\n\nПроект: {project_name}\nДата и время: {format_datetime_human(starts_at)}\nОписание: {description or "-"}{place}')
    async def notify_meeting_cancelled(self, telegram_id:int|None, project_name:str, kind:str, starts_at:str|None, description:str|None, cancelled_by:str|None=None):
        title = 'Встреча' if kind == 'meeting' else 'Созвон'
        await self.safe_send(telegram_id, f'{title} отменен.\n\nПроект: {project_name}\nДата и время: {format_datetime_human(starts_at) if starts_at else "-"}\nОписание: {description or "-"}\nОтменил: {cancelled_by or "-"}')
    async def notify_meeting_reminder(self, telegram_id:int|None, kind:str, starts_at:str|None, description:str|None, location:str|None=None, label:str='скоро'):
        type_label = 'Встреча' if kind == 'meeting' else 'Созвон'
        event_name = (description or type_label).strip() or type_label
        place = f'\nМесто: {location}' if kind == 'meeting' and location else ''
        await self.safe_send(telegram_id, f'Напоминание: {event_name} — {label}.\n\nТип: {type_label}\nДата и время: {format_datetime_human(starts_at) if starts_at else "-"}{place}')
