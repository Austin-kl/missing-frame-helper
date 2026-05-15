from __future__ import annotations
from app.config import Settings
from app.models import User, Project, BotRole


def _norm(value: str | None) -> str:
    return (value or '').strip().lower().replace(' ', '_')


def project_stage(project: Project | None) -> str:
    if not project:
        return ''
    # `stage` is the bot-facing lifecycle value. Some older records used
    # passport_status / approval_status as lifecycle markers, so keep fallbacks.
    return _norm(project.stage or project.approval_status or project.status)


def is_restricted_project_stage(project: Project | None) -> bool:
    stage = project_stage(project)
    return stage in {
        'discussion', 'approval', 'on_discussion', 'on_approval',
        'на_обсуждении', 'на_согласовании',
    }


def is_chief_admin(user: User | None, settings: Settings) -> bool:
    """Global owner-level access.

    ADMIN_TELEGRAM_IDS is only a bootstrap fallback. Permanent roles are stored
    in the bot database, not in editable Bitrix profile fields.
    """
    return bool(
        user
        and (
            user.bot_role == BotRole.CHIEF_ADMIN
            or (user.telegram_id in settings.admin_ids if user.telegram_id else False)
        )
    )


def is_direction_admin(user: User | None, settings: Settings) -> bool:
    return bool(user and (user.bot_role == BotRole.DIRECTION_ADMIN or is_chief_admin(user, settings)))


def is_admin(user: User | None, settings: Settings) -> bool:
    return is_chief_admin(user, settings) or is_direction_admin(user, settings)


def is_project_responsible(user: User | None, project: Project | None) -> bool:
    """Project-scoped manager.

    Responsibility is stored in the bot DB and can be reassigned by chief/admins.
    It can originate from Bitrix owner/responsible fields during sync.
    """
    return bool(
        user
        and project
        and user.bitrix_user_id
        and project.responsible_bitrix_user_id
        and int(project.responsible_bitrix_user_id) == int(user.bitrix_user_id)
    )


def can_edit_passport(user: User | None, project: Project | None, settings: Settings) -> bool:
    """Only admins and the assigned project responsible can create/update passports."""
    return is_admin(user, settings) or is_project_responsible(user, project)


def can_manage_team(user: User | None, project: Project | None, settings: Settings) -> bool:
    """Only admins and the assigned project responsible can collect/update project team."""
    return can_edit_passport(user, project, settings)


def can_create_project_task(user: User | None, project: Project | None, settings: Settings) -> bool:
    """Only admins and the assigned project responsible can create Bitrix tasks from Mini App."""
    return can_edit_passport(user, project, settings)


def can_schedule_project_meeting(user: User | None, project: Project | None, settings: Settings) -> bool:
    """Only admins and the assigned project responsible can schedule meetings/calls."""
    return can_edit_passport(user, project, settings)


def can_assign_project_responsible(user: User | None, project: Project | None, settings: Settings) -> bool:
    """Only chief admin and direction admins can set/change project responsible."""
    return is_admin(user, settings)


def can_manage_project(user: User | None, project: Project | None, settings: Settings) -> bool:
    """Backward-compatible alias for project-scoped management actions."""
    return can_edit_passport(user, project, settings)


def can_view_project(user: User | None, project: Project | None, settings: Settings) -> bool:
    """Project visibility rules.

    - Linked employees can open normal/current/completed projects.
    - Projects on discussion/approval are restricted to admins and project responsible.
    - Management actions remain separately protected by can_edit_passport/etc.
    """
    if not user or not project:
        return False
    if is_restricted_project_stage(project):
        return can_manage_project(user, project, settings)
    return True
