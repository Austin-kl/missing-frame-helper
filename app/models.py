from __future__ import annotations
from enum import StrEnum
from typing import Any, Optional
from pydantic import BaseModel, Field

class BotRole(StrEnum):
    CHIEF_ADMIN = 'chief_admin'
    DIRECTION_ADMIN = 'direction_admin'
    EMPLOYEE = 'employee'

class User(BaseModel):
    id: Optional[int] = None
    telegram_id: Optional[int] = None
    telegram_username: Optional[str] = None
    full_name: Optional[str] = None
    bitrix_user_id: Optional[int] = None
    email: Optional[str] = None
    phone: Optional[str] = None
    bitrix_department_id: Optional[int] = None
    department_name: Optional[str] = None
    bitrix_position: Optional[str] = None
    bot_role: str = BotRole.EMPLOYEE
    production_direction: Optional[str] = None
    is_active: bool = True
    raw_json: dict[str, Any] = Field(default_factory=dict)

class Project(BaseModel):
    id: Optional[int] = None
    bitrix_project_id: int
    title: str
    description: Optional[str] = None
    status: Optional[str] = None
    stage: str = 'active'
    owner_bitrix_user_id: Optional[int] = None
    responsible_bitrix_user_id: Optional[int] = None
    responsible_telegram_id: Optional[int] = None
    members_json: list[Any] = Field(default_factory=list)
    project_deadline: Optional[str] = None
    bitrix_url: Optional[str] = None
    raw_json: dict[str, Any] = Field(default_factory=dict)
    client_name: Optional[str] = None
    project_type: Optional[str] = None
    project_priority: Optional[str] = None
    project_folder_url: Optional[str] = None
    passport_required: bool = True
    passport_deadline: Optional[str] = None
    passport_status: str = 'not_created'
    passport_url: Optional[str] = None
    passport_pdf_url: Optional[str] = None
    approval_status: Optional[str] = None


class ProjectMetaUpdateRequest(BaseModel):
    telegram_id: int
    client_name: Optional[str] = None
    project_type: Optional[str] = None
    project_stage: str = 'active'
    project_priority: Optional[str] = None
    project_folder_url: Optional[str] = None
    passport_deadline: Optional[str] = None
    approval_status: Optional[str] = None

class Task(BaseModel):
    id: Optional[int] = None
    bitrix_task_id: int
    bitrix_project_id: Optional[int] = None
    title: str
    description: Optional[str] = None
    status: Optional[str] = None
    real_status: Optional[str] = None
    priority: Optional[str] = None
    deadline: Optional[str] = None
    created_by_bitrix_user_id: Optional[int] = None
    responsible_bitrix_user_id: Optional[int] = None
    responsible_telegram_id: Optional[int] = None
    accomplices_json: list[Any] = Field(default_factory=list)
    auditors_json: list[Any] = Field(default_factory=list)
    task_stage: Optional[str] = None
    task_type: Optional[str] = None
    task_importance: Optional[str] = None
    notify_enabled: bool = True
    bitrix_url: Optional[str] = None
    raw_json: dict[str, Any] = Field(default_factory=dict)

class Meeting(BaseModel):
    id: Optional[int] = None
    bitrix_event_id: str
    bitrix_project_id: Optional[int] = None
    title: str
    description: Optional[str] = None
    starts_at: Optional[str] = None
    ends_at: Optional[str] = None
    meeting_link: Optional[str] = None
    location: Optional[str] = None
    organizer_bitrix_user_id: Optional[int] = None
    participants_json: list[Any] = Field(default_factory=list)
    bitrix_url: Optional[str] = None
    raw_json: dict[str, Any] = Field(default_factory=dict)

class PassportSaveRequest(BaseModel):
    telegram_id: int
    fields: dict[str, Any]
    change_comment: Optional[str] = None

class WeeklyReportRequest(BaseModel):
    telegram_id: int
    period: str
    direction: Optional[str] = None
    projects: Optional[str] = None
    done: str
    todo: str
    learned: str

class TaskCreateRequest(BaseModel):
    telegram_id: int
    project_id: int
    title: str
    description: Optional[str] = None
    responsible_bitrix_user_id: int
    deadline: Optional[str] = None
    accomplices: list[int] = Field(default_factory=list)
    auditors: list[int] = Field(default_factory=list)
    task_stage: Optional[str] = None
    task_type: Optional[str] = None
    task_importance: Optional[str] = None
    notify_enabled: bool = True

class TeamMemberInput(BaseModel):
    bitrix_user_id: int
    project_role: str
    responsibility_comment: Optional[str] = None

class ProjectTeamSaveRequest(BaseModel):
    telegram_id: int
    members: list[TeamMemberInput]

class RoleAssignRequest(BaseModel):
    telegram_id: int
    target_bitrix_user_id: int
    role: str
    direction: Optional[str] = None
    comment: Optional[str] = None


class ProjectResponsibleAssignRequest(BaseModel):
    telegram_id: int
    target_bitrix_user_id: int
    comment: Optional[str] = None

class MeetingCreateRequest(BaseModel):
    telegram_id: int
    project_id: Optional[int] = None
    kind: str  # call | meeting
    starts_at: str
    description: str
    location: Optional[str] = None
    participant_bitrix_user_ids: list[int] = Field(default_factory=list)
    all_employees: bool = False


class CalendarSyncCreateRequest(BaseModel):
    telegram_id: int
    provider: str  # apple | google
    title: str = 'Missing Frame'
    selected_bitrix_user_ids: list[int] = Field(default_factory=list)
    selected_telegram_ids: list[int] = Field(default_factory=list)
    include_meetings: bool = True
    include_tasks: bool = True

class MeetingCancelRequest(BaseModel):
    telegram_id: int
