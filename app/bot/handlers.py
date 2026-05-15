from __future__ import annotations
import os, asyncio, time
from aiogram import F, Router
from aiogram.filters import Command
from aiogram.types import CallbackQuery, FSInputFile, URLInputFile, InlineKeyboardButton, InlineKeyboardMarkup, Message, WebAppInfo
from app.bot.keyboards import main_menu, projects_menu, project_list, project_card, reports_menu, profile_menu, admin_menu
from app.config import Settings
from app.models import User, BotRole
from app.services.access import is_admin, can_edit_passport, can_view_project, can_assign_project_responsible, can_schedule_project_meeting
from app.services.bitrix_client import BitrixClient
from app.storage.sql_storage import SQLStorage
from app.utils import clean_username, format_datetime_human

def build_router(settings: Settings, storage: SQLStorage) -> Router:
    router=Router(); bitrix=BitrixClient(settings)
    _access_cache: dict[int, tuple[float, User]] = {}
    _access_cache_ttl = 90
    def _stage_label(value: str | None) -> str:
        return {'discussion':'обсуждение','approval':'согласование','active':'в работе','completed':'завершен'}.get(str(value or '').lower(), value or '-')
    def _raw_values_match_username(raw: dict, target_username: str) -> bool:
        target = clean_username(target_username)
        if not target:
            return False
        for key, value in (raw or {}).items():
            if value is None:
                continue
            values = value if isinstance(value, list) else [value]
            for item in values:
                if isinstance(item, dict):
                    for nested in item.values():
                        if isinstance(nested, str) and clean_username(nested) == target:
                            return True
                elif isinstance(item, str) and clean_username(item) == target:
                    return True
        return False

    async def ensure_access(obj) -> User | None:
        tg = obj.from_user
        if not tg:
            return None

        cached = _access_cache.get(int(tg.id))
        if cached and cached[0] > time.monotonic():
            return cached[1]

        # If user is already linked by stable telegram_id, allow access immediately.
        user = await storage.get_user_by_telegram(tg.id)
        if user:
            _access_cache[int(tg.id)] = (time.monotonic() + _access_cache_ttl, user)
        if user:
            return user

        # Sync Bitrix employees. Telegram username can be stored either in the exact
        # configured field or in a Bitrix-generated custom field. If Bitrix answers
        # 403 / non-json HTML, do not crash Telegram webhook: use the cached DB users.
        bitrix_users = []
        try:
            bitrix_users = await bitrix.list_users()
            for bu in bitrix_users:
                old = await storage.get_user_by_bitrix(bu.bitrix_user_id) if bu.bitrix_user_id else None
                if old and old.bot_role != 'employee':
                    bu.bot_role = old.bot_role
                await storage.upsert_user(bu)
        except Exception as exc:
            print(f'Bitrix user lookup skipped in ensure_access: {type(exc).__name__}: {str(exc)[:300]}')

        if not tg.username:
            return None

        # Normal path: field was parsed into users.telegram_username.
        candidate = await storage.get_user_by_username(tg.username)

        # Fallback: Bitrix UI may show the label UF_USR_TELEGRAM_USERNAME while the
        # real API key is different. Find a raw field value equal to Telegram username.
        if not candidate and bitrix_users:
            target = clean_username(tg.username)
            for bu in bitrix_users:
                if clean_username(bu.telegram_username) == target or _raw_values_match_username(bu.raw_json, tg.username):
                    candidate = await storage.get_user_by_bitrix(bu.bitrix_user_id) if bu.bitrix_user_id else None
                    if not candidate:
                        candidate = bu
                    break

        if not candidate:
            return None

        candidate.telegram_id = tg.id
        candidate.telegram_username = tg.username
        candidate.full_name = candidate.full_name or tg.full_name
        if tg.id in settings.admin_ids:
            candidate.bot_role = BotRole.CHIEF_ADMIN
        saved = await storage.upsert_user(candidate)
        if saved:
            _access_cache[int(tg.id)] = (time.monotonic() + _access_cache_ttl, saved)
        return saved
    @router.message(Command('start'))
    async def start(message:Message):
        user=await ensure_access(message)
        if not user:
            await message.answer('Доступ запрещен. Добавьте Telegram username в поле UF_USR_TELEGRAM_USERNAME профиля Bitrix и запустите /start снова.')
            return
        await message.answer('Missing Frame Project Bot\n\nВыберите раздел:', reply_markup=main_menu(is_admin(user,settings), settings.PUBLIC_BASE_URL, message.from_user.id))
    @router.callback_query(F.data=='menu:back')
    async def back(q:CallbackQuery):
        user=await ensure_access(q); await q.message.edit_text('Выберите раздел:', reply_markup=main_menu(is_admin(user,settings), settings.PUBLIC_BASE_URL, q.from_user.id)); await q.answer()
    @router.callback_query(F.data=='menu:meetings')
    async def meetings(q:CallbackQuery):
        user=await ensure_access(q)
        if not user: await q.answer('Нет доступа', show_alert=True); return
        await q.message.edit_text('Встречи / созвоны:', reply_markup=InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text='Открыть встречи / созвоны', web_app=WebAppInfo(url=f'{settings.PUBLIC_BASE_URL.rstrip("/")}/static/meetings.html?v=8_2_ios&telegram_id={q.from_user.id}'))],
            [InlineKeyboardButton(text='Назад', callback_data='menu:back')]
        ])); await q.answer()

    @router.callback_query(F.data=='menu:projects')
    async def menu_projects(q:CallbackQuery):
        user=await ensure_access(q)
        if not user: await q.answer('Нет доступа', show_alert=True); return
        await q.message.edit_text('Проекты:', reply_markup=projects_menu(is_admin(user,settings))); await q.answer()
    @router.callback_query(F.data.startswith('projects:'))
    async def projects_filter(q:CallbackQuery):
        user=await ensure_access(q)
        if not user: await q.answer('Нет доступа', show_alert=True); return
        kind=q.data.split(':',1)[1]
        if kind in {'discussion','approval'} and not is_admin(user,settings): await q.answer('Доступ к проектам на обсуждении и согласовании есть только у администраторов и ответственных.', show_alert=True); return
        projects=await storage.list_user_projects(q.from_user.id) if kind=='mine' else await storage.list_projects(kind)
        title={'active':'Текущие проекты','mine':'Мои проекты','discussion':'Проекты на обсуждении','approval':'Проекты на согласовании','completed':'Завершенные проекты'}.get(kind,'Проекты')
        if not projects: await q.message.edit_text(f'{title}\n\nПроекты не найдены. Бот синхронизирует Bitrix автоматически. Проверьте права webhook, исходящий webhook Bitrix и доступность сервера.', reply_markup=projects_menu(is_admin(user,settings)))
        else: await q.message.edit_text(title, reply_markup=project_list(projects))
        await q.answer()
    @router.callback_query(F.data.startswith('project:'))
    async def open_project(q:CallbackQuery):
        user=await ensure_access(q); project_id=int(q.data.split(':')[1]); project=await storage.get_project(project_id)
        if not project or not can_view_project(user,project,settings): await q.answer('Нет доступа или проект не найден', show_alert=True); return
        await q.answer()
        passport, team, responsible_user = await asyncio.gather(
            storage.get_passport(project_id),
            storage.list_project_team(project_id),
            storage.get_user_by_bitrix(project.responsible_bitrix_user_id) if project.responsible_bitrix_user_id else asyncio.sleep(0, result=None),
        )
        can_manage=can_edit_passport(user,project,settings)
        can_assign=can_assign_project_responsible(user,project,settings)
        word_status = 'создан' if passport and (passport.get('pdf_url') or project.passport_pdf_url) else 'не создан'
        responsible_name = responsible_user.full_name if responsible_user and responsible_user.full_name else '-'
        text=f'Проект: {project.title}\n\nСтатус: {project.status or "-"}\nСтадия: {_stage_label(project.stage)}\nКлиент: {project.client_name or "-"}\nТип: {project.project_type or "-"}\nОтветственный: {responsible_name}\nКоманда: {len(team)} чел.\nПаспорт: {"создан" if passport else "не создан"}\nWord: {word_status}'
        await q.message.edit_text(text, reply_markup=project_card(project,bool(passport),can_manage,settings.PUBLIC_BASE_URL.rstrip('/'), bool(team), can_assign, False))
    @router.callback_query(F.data.startswith('passport:docx:'))
    async def docx(q:CallbackQuery):
        user=await ensure_access(q); project_id=int(q.data.split(':')[-1]); project=await storage.get_project(project_id)
        if not can_view_project(user,project,settings): await q.answer('Нет доступа', show_alert=True); return
        passport=await storage.get_passport(project_id)
        if not passport or not passport.get('pdf_url'):
            await q.answer('Word файл еще не создан', show_alert=True); return

        # Always send DOCX as a Telegram file. Public Supabase links are optional
        # backups and may fail if the bucket is not public/created.
        candidates=[]
        url=str(passport.get('pdf_url') or '')
        if url.startswith('/generated/'):
            candidates.append(os.path.join(settings.GENERATED_DIR, url.split('/generated/',1)[1]))
        try:
            version=int(passport.get('current_version') or 1)
            candidates.append(os.path.join(settings.GENERATED_DIR, f'passport_project_{project_id}_v{version}.docx'))
        except Exception:
            pass
        # Fallback: latest local file for the project.
        try:
            prefix=f'passport_project_{project_id}_v'
            files=[os.path.join(settings.GENERATED_DIR,f) for f in os.listdir(settings.GENERATED_DIR) if f.startswith(prefix) and f.endswith('.docx')]
            files.sort(key=lambda x: os.path.getmtime(x), reverse=True)
            candidates.extend(files)
        except Exception:
            pass
        for local_path in candidates:
            if local_path and os.path.exists(local_path):
                await q.message.answer_document(FSInputFile(local_path), caption=f'Паспорт проекта: {project.title}')
                await q.answer(); return
        await q.answer('Файл не найден на сервере. Обновите паспорт, чтобы пересоздать Word файл.', show_alert=True)
    @router.callback_query(F.data.startswith('passport:versions:'))
    async def versions(q:CallbackQuery):
        user=await ensure_access(q); project_id=int(q.data.split(':')[-1]); project=await storage.get_project(project_id)
        if not can_view_project(user,project,settings): await q.answer('Нет доступа', show_alert=True); return
        versions=await storage.list_passport_versions(project_id); lines=[f'v{v["version_number"]} - {format_datetime_human(str(v.get("created_at")))}' for v in versions[:20]] or ['Версий нет']
        await q.message.edit_text('История версий:\n\n'+'\n'.join(lines), reply_markup=InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text='Назад', callback_data=f'project:{project_id}')]])); await q.answer()
    @router.callback_query(F.data=='menu:profile')
    async def profile(q:CallbackQuery):
        user=await ensure_access(q)
        if not user: await q.answer('Нет доступа', show_alert=True); return
        projects, tasks = await asyncio.gather(storage.list_user_projects(q.from_user.id), storage.list_tasks_for_user(q.from_user.id))
        department = user.department_name or None
        if not department or str(department).isdigit():
            try:
                resolved_department = await bitrix.resolve_department_name_for_user(user)
                if resolved_department:
                    user.department_name = resolved_department
                    saved_user = await storage.upsert_user(user)
                    user = saved_user or user
                    department = resolved_department
            except Exception as exc:
                print(f'Department resolve skipped: {type(exc).__name__}: {str(exc)[:200]}')
        department = department or '-'
        text=f'Личный профиль\n\nФИО: {user.full_name or "-"}\nTelegram: @{user.telegram_username or "-"}\nEmail: {user.email or "-"}\nТелефон: {user.phone or "-"}\nОтдел: {department}\nРоль: {user.bot_role}\n\nПроекты: {len(projects)}\nЗадачи: {len(tasks)}'
        await q.message.edit_text(text, reply_markup=profile_menu(settings.PUBLIC_BASE_URL, q.from_user.id)); await q.answer()
    @router.callback_query(F.data=='profile:tasks')
    async def my_tasks(q:CallbackQuery):
        user=await ensure_access(q)
        if not user: await q.answer('Нет доступа', show_alert=True); return
        tasks=await storage.list_tasks_for_user(q.from_user.id)
        lines=[f'- {t.title}\n  проект: {t.bitrix_project_id or "-"}; дедлайн: {format_datetime_human(t.deadline) if t.deadline else "без срока"}' for t in tasks[:30]] or ['Задач не найдено.']
        await q.message.edit_text('Мои задачи:\n\n'+'\n'.join(lines), reply_markup=profile_menu(settings.PUBLIC_BASE_URL, q.from_user.id)); await q.answer()
    @router.callback_query(F.data=='profile:meetings')
    async def my_meetings_fallback(q:CallbackQuery):
        user=await ensure_access(q)
        if not user: await q.answer('Нет доступа', show_alert=True); return
        meetings=await storage.list_meetings_for_user(q.from_user.id)
        lines=[f'- {m.title} — {format_datetime_human(m.starts_at) if m.starts_at else "без времени"}\n  {m.description or "-"}\n  Место: {m.location or "-"}' for m in meetings[:30]] or ['Созвоны / встречи не найдены.']
        await q.message.edit_text('Созвоны / встречи:\n\n'+'\n'.join(lines), reply_markup=profile_menu(settings.PUBLIC_BASE_URL, q.from_user.id)); await q.answer()

    @router.callback_query(F.data=='menu:structure')
    async def structure(q:CallbackQuery):
        text = (
            '<b>Структура продакшена</b>\n\n'
            '<b>Руководитель продакшена:</b> Гиззатов Антон  +79000272774\n'
            '<b>Руководитель Технического направления:</b> Гимадинов Александр +79221003230\n\n'
            '<b>Руководитель Креативного направления:</b> Беликова Анна +79168492232\n'
            '<b>Руководитель маркетингового направления:</b> Евтеева Екатерина +79060191042\n\n'
            '<b>Сотрудники креативного направления:</b>\n'
            '🍀 <b>Заместитель руководителя:</b> Бриевская Анастасия +79255511381\n'
            '🍀 <b>Художник постановщик:</b> Корнилова Валерия +79995672513\n'
            '🍀 <b>Помощник художника постановщика:</b> Мишкина Елизавета +79236895254\n'
            '🍀 <b>Графический дизайнер:</b> Киреева Снежана +79777198142\n'
            '🍀 <b>Креатор:</b> Пономарев Никита 89192307313\n\n'
            '<b>Сотрудники технического направления:</b>\n'
            '🍀 <b>Оператор:</b> Богданов Егор +79267126567\n'
            '🍀 <b>3D VFX-дизайнер:</b> Яковлев Ростислав +79032109055\n\n'
            '<b>Сотрудники маркетингового направления:</b>\n'
            '🍀 <b>Заместитель руководителя:</b> Шелевич Эвелина +79529628430\n'
            '🍀 <b>Креативный продюсер:</b> Кошлакова Анастасия +79851225581\n'
            '🍀 <b>Маркетолог:</b> Надин Александр +79530336621'
        )
        await q.message.edit_text(
            text,
            parse_mode='HTML',
            reply_markup=InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text='Назад', callback_data='menu:back')]])
        )
        await q.answer()
    @router.callback_query(F.data=='menu:links')
    async def links(q:CallbackQuery):
        user=await ensure_access(q)
        if not user: await q.answer('Нет доступа', show_alert=True); return
        base=(settings.SUPABASE_URL or '').rstrip('/')
        bucket=settings.SUPABASE_STORAGE_BUCKET or 'mf-bot-files'
        files=['Brandbook.pdf','Guideline.pdf','Regulations.pdf']
        if not base:
            await q.answer('SUPABASE_URL не заполнен в .env', show_alert=True); return
        await q.answer('Отправляю файлы')
        for name in files:
            url=f'{base}/storage/v1/object/public/{bucket}/links/{name}'
            try:
                await q.message.answer_document(URLInputFile(url, filename=name))
            except Exception:
                await q.message.answer(f'Не удалось отправить файл: {name}\nПроверьте bucket {bucket}/links и публичный доступ.')
    @router.callback_query(F.data=='menu:reports')
    async def reports(q:CallbackQuery):
        user=await ensure_access(q)
        if not user: await q.answer('Нет доступа', show_alert=True); return
        await q.message.edit_text('Отчеты:', reply_markup=reports_menu(settings.PUBLIC_BASE_URL.rstrip('/'), is_admin(user,settings), q.from_user.id)); await q.answer()
    @router.callback_query(F.data=='menu:admin')
    async def admin(q:CallbackQuery):
        user=await ensure_access(q)
        if not is_admin(user,settings): await q.answer('Нет доступа', show_alert=True); return
        await q.message.edit_text('Администрирование:', reply_markup=admin_menu(settings.PUBLIC_BASE_URL.rstrip('/'), q.from_user.id)); await q.answer()
    return router
