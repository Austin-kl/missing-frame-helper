from __future__ import annotations
from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton, WebAppInfo
from app.models import Project


def main_menu(is_admin: bool=False, base_url: str | None=None, telegram_id: int | None=None) -> InlineKeyboardMarkup:
    meeting_button = (
        InlineKeyboardButton(text='Встречи / созвоны', web_app=WebAppInfo(url=f'{base_url.rstrip("/")}/static/meetings.html?v=8_2_ios&telegram_id={telegram_id}'))
        if base_url and telegram_id else
        InlineKeyboardButton(text='Встречи / созвоны', callback_data='menu:meetings')
    )
    rows=[
        [InlineKeyboardButton(text='Проекты', callback_data='menu:projects')],
        [meeting_button],
        [InlineKeyboardButton(text='Личный профиль', callback_data='menu:profile')],
        [InlineKeyboardButton(text='Структура продакшена', callback_data='menu:structure')],
        [InlineKeyboardButton(text='Основные ссылки', callback_data='menu:links')],
        [InlineKeyboardButton(text='Отчеты', callback_data='menu:reports')],
    ]
    if is_admin:
        rows.append([InlineKeyboardButton(text='Администрирование', callback_data='menu:admin')])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def projects_menu(is_admin: bool) -> InlineKeyboardMarkup:
    # Show lifecycle filters to everyone. Backend still blocks discussion/approval
    # projects for ordinary employees; completed projects are readable.
    rows=[
        [InlineKeyboardButton(text='Текущие проекты', callback_data='projects:active')],
        [InlineKeyboardButton(text='Мои проекты', callback_data='projects:mine')],
        [InlineKeyboardButton(text='Проекты на обсуждении', callback_data='projects:discussion')],
        [InlineKeyboardButton(text='Проекты на согласовании', callback_data='projects:approval')],
        [InlineKeyboardButton(text='Завершенные проекты', callback_data='projects:completed')],
        [InlineKeyboardButton(text='Назад', callback_data='menu:back')],
    ]
    return InlineKeyboardMarkup(inline_keyboard=rows)


def project_list(projects:list[Project]) -> InlineKeyboardMarkup:
    rows=[[InlineKeyboardButton(text=p.title[:60], callback_data=f'project:{p.bitrix_project_id}')] for p in projects[:80]]
    rows.append([InlineKeyboardButton(text='Назад', callback_data='menu:projects')])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def project_card(project:Project, passport_exists:bool, can_manage:bool, base_url:str, team_exists:bool=False, can_assign_responsible:bool=False, can_schedule_meeting:bool=False) -> InlineKeyboardMarkup:
    rows=[]
    if passport_exists:
        rows.append([InlineKeyboardButton(text='Открыть паспорт', web_app=WebAppInfo(url=f'{base_url}/static/passport.html?mode=view&project_id={project.bitrix_project_id}'))])

    if can_assign_responsible:
        label='Изменить ответственного' if project.responsible_bitrix_user_id else 'Назначить ответственного'
        rows.append([InlineKeyboardButton(text=label, web_app=WebAppInfo(url=f'{base_url}/static/responsible.html?project_id={project.bitrix_project_id}'))])


    # Management flow: first collect the team, only then allow passport creation/update.
    if can_manage:
        if not team_exists:
            rows.append([InlineKeyboardButton(text='Сформировать команду', web_app=WebAppInfo(url=f'{base_url}/static/team_v79.html?v=8_2_ios_roles&project_id={project.bitrix_project_id}'))])
        else:
            rows.append([InlineKeyboardButton(text='Изменить команду', web_app=WebAppInfo(url=f'{base_url}/static/team_v79.html?v=8_2_ios_roles&project_id={project.bitrix_project_id}'))])
            if not passport_exists:
                rows.append([InlineKeyboardButton(text='Создать паспорт проекта', web_app=WebAppInfo(url=f'{base_url}/static/passport.html?mode=create&project_id={project.bitrix_project_id}'))])
            else:
                rows.append([InlineKeyboardButton(text='Обновить паспорт', web_app=WebAppInfo(url=f'{base_url}/static/passport.html?mode=edit&project_id={project.bitrix_project_id}'))])
            rows.append([InlineKeyboardButton(text='Создать задачу', web_app=WebAppInfo(url=f'{base_url}/static/task_create.html?project_id={project.bitrix_project_id}') )])

    if passport_exists:
        rows.append([InlineKeyboardButton(text='Скачать Word файл', callback_data=f'passport:docx:{project.bitrix_project_id}')])
        rows.append([InlineKeyboardButton(text='История версий', callback_data=f'passport:versions:{project.bitrix_project_id}')])
    if project.bitrix_url:
        rows.append([InlineKeyboardButton(text='Открыть проект в Bitrix', url=project.bitrix_url)])
    rows.append([InlineKeyboardButton(text='Назад', callback_data='projects:active')])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def profile_menu(base_url: str | None=None, telegram_id: int | None=None) -> InlineKeyboardMarkup:
    if base_url and telegram_id:
        rows=[
            [InlineKeyboardButton(text='Мои задачи', web_app=WebAppInfo(url=f'{base_url.rstrip("/")}/static/my_tasks.html?telegram_id={telegram_id}'))],
            [InlineKeyboardButton(text='Мои созвоны / встречи', web_app=WebAppInfo(url=f'{base_url.rstrip("/")}/static/my_meetings.html?v=8_2_ios&telegram_id={telegram_id}'))],
            [InlineKeyboardButton(text='Назад', callback_data='menu:back')],
        ]
    else:
        rows=[
            [InlineKeyboardButton(text='Мои задачи', callback_data='profile:tasks')],
            [InlineKeyboardButton(text='Назад', callback_data='menu:back')],
        ]
    return InlineKeyboardMarkup(inline_keyboard=rows)


def reports_menu(base_url:str, is_admin:bool, telegram_id:int) -> InlineKeyboardMarkup:
    rows=[[InlineKeyboardButton(text='Написать еженедельный отчет', web_app=WebAppInfo(url=f'{base_url}/static/report.html?telegram_id={telegram_id}'))]]
    if is_admin:
        rows.append([InlineKeyboardButton(text='Просмотреть отчеты', web_app=WebAppInfo(url=f'{base_url}/static/reports_admin.html?telegram_id={telegram_id}'))])
    rows.append([InlineKeyboardButton(text='Назад', callback_data='menu:back')])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def admin_menu(base_url:str, telegram_id:int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text='Назначить роли', web_app=WebAppInfo(url=f'{base_url}/static/role_admin.html?telegram_id={telegram_id}'))],
        [InlineKeyboardButton(text='Синхронизация календарей', web_app=WebAppInfo(url=f'{base_url}/static/calendar_sync.html?v=8_2_ios&telegram_id={telegram_id}'))],
        [InlineKeyboardButton(text='Назад', callback_data='menu:back')],
    ])
