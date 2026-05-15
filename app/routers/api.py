from __future__ import annotations
import asyncio
from fastapi import APIRouter, HTTPException, Request, BackgroundTasks
from fastapi.responses import PlainTextResponse, HTMLResponse
from urllib.parse import parse_qs
from app.models import PassportSaveRequest, WeeklyReportRequest, TaskCreateRequest, ProjectTeamSaveRequest, RoleAssignRequest, ProjectResponsibleAssignRequest, MeetingCreateRequest, CalendarSyncCreateRequest, MeetingCancelRequest
from app.services.access import can_edit_passport, can_manage_team, can_create_project_task, can_view_project, is_admin, can_assign_project_responsible, can_schedule_project_meeting
from app.services.document_service import DocumentService
from app.services.docx_passport import PROJECT_ROLES
from app.utils import week_key, format_datetime_human
from app.services.calendar_sync import new_ics_token, build_ics, build_google_auth_url, exchange_google_code, push_google_sync, push_all_google_syncs, push_google_entity, delete_google_entity

router=APIRouter(prefix='/api')
def st(request:Request): return request.app.state.storage
def s(request:Request): return request.app.state.settings
def bx(request:Request): return request.app.state.bitrix
async def current_user(request:Request, telegram_id:int): return await st(request).get_user_by_telegram(telegram_id)


STAGE_FROM_PASSPORT = {
    'обсуждение': 'discussion',
    'согласование': 'approval',
    'в работе': 'active',
    'завершен': 'completed',
    'завершён': 'completed',
}
STAGE_TO_LABEL = {
    'discussion': 'обсуждение',
    'approval': 'согласование',
    'active': 'в работе',
    'completed': 'завершен',
}

def normalize_project_stage(value: str | None) -> str | None:
    v = (value or '').strip().lower().replace('ё', 'е')
    if not v:
        return None
    return STAGE_FROM_PASSPORT.get(v) or ({'discussion':'discussion','approval':'approval','active':'active','completed':'completed'}.get(v))

async def enrich_meetings_with_projects(request: Request, meetings_: list):
    project_ids = sorted({int(m.bitrix_project_id) for m in meetings_ if m.bitrix_project_id})
    projects = await asyncio.gather(*[st(request).get_project(pid) for pid in project_ids]) if project_ids else []
    by_id = {int(p.bitrix_project_id): p for p in projects if p}
    result=[]
    for m in sorted(meetings_, key=lambda x: x.starts_at or ''):
        d=m.model_dump()
        p=by_id.get(int(m.bitrix_project_id)) if m.bitrix_project_id else None
        d['project_title']=p.title if p else ('Без проекта' if not m.bitrix_project_id else str(m.bitrix_project_id))
        d['starts_at_human']=format_datetime_human(m.starts_at)
        d['kind']=((m.raw_json or {}).get('kind') or ('meeting' if (m.location or '').strip() else 'call'))
        return_kind = d['kind']
        d['kind_label']='Встреча' if return_kind == 'meeting' else 'Созвон'
        d['participants_names']=[(x.get('name') or x.get('full_name') or x.get('username') or str(x.get('id') or x.get('bitrix_user_id') or '')) for x in (m.participants_json or []) if isinstance(x, dict)]
        result.append(d)
    return result
@router.get('/health')
async def health(): return {'status':'ok'}


@router.post('/webhooks/bitrix/{secret}')
async def bitrix_event_webhook(secret: str, request: Request, background_tasks: BackgroundTasks):
    """Receive Bitrix outgoing webhook events and trigger automatic sync.

    Bitrix may send JSON or form-encoded data depending on webhook type.
    We do not trust the event payload as a data source; it is only a trigger.
    The actual data is re-read from Bitrix via REST API and saved into DB.
    """
    settings = s(request)
    if secret != settings.BITRIX_EVENT_SECRET:
        raise HTTPException(403, 'Bad Bitrix event secret')
    if not settings.BITRIX_EVENT_SYNC_ENABLED:
        return {'ok': True, 'sync': 'disabled'}

    content_type = request.headers.get('content-type', '')
    payload = {}
    try:
        if 'application/json' in content_type:
            payload = await request.json()
        else:
            body = (await request.body()).decode('utf-8', errors='ignore')
            parsed = parse_qs(body)
            payload = {k: (v[0] if len(v) == 1 else v) for k, v in parsed.items()}
    except Exception:
        payload = {'raw': (await request.body()).decode('utf-8', errors='ignore')[:1000]}

    # Run synchronization after the HTTP response so Bitrix does not wait.
    background_tasks.add_task(request.app.state.sync_service.full_sync)
    return {'ok': True, 'queued': True, 'event': payload.get('event') or payload.get('EVENT')}

@router.get('/debug/bitrix/users')
async def debug_bitrix_users(request:Request):
    # Local diagnostic endpoint: shows what Telegram-related fields Bitrix API returns.
    # Use only during setup; do not expose publicly in production.
    try:
        bitrix_users = await bx(request).list_users()
    except Exception as exc:
        return {'ok': False, 'error': type(exc).__name__, 'message': str(exc)[:500], 'cached_users': [u.model_dump() for u in await st(request).list_users()]}
    result=[]
    for u in bitrix_users:
        raw = u.raw_json or {}
        telegram_like = {k:v for k,v in raw.items() if 'TELEGRAM' in str(k).upper() or (isinstance(v,str) and ('t.me/' in v.lower() or v.startswith('@')))}
        result.append({'bitrix_user_id':u.bitrix_user_id,'full_name':u.full_name,'parsed_telegram_username':u.telegram_username,'telegram_like_raw_fields':telegram_like})
    return {'ok': True, 'users':result}

@router.get('/debug/bitrix/projects')
async def debug_bitrix_projects(request:Request):
    projects, debug = await bx(request).list_projects_with_debug()
    return {'count': len(projects), 'projects': [p.model_dump() for p in projects], 'debug': debug}
@router.post('/sync/bitrix/full')
async def sync_full(request:Request): return {'ok':True,'result':await request.app.state.sync_service.full_sync()}
@router.get('/projects')
async def list_projects_api(request:Request, telegram_id:int, stage:str|None=None):
    user=await current_user(request,telegram_id)
    if not user: raise HTTPException(403,'No access')
    projects=await st(request).list_projects(stage)
    return {'projects':[p.model_dump() for p in projects if can_view_project(user,p,s(request))]}

@router.get('/projects/{project_id}')
async def get_project(project_id:int, request:Request, telegram_id:int|None=None):
    project=await st(request).get_project(project_id)
    if not project: raise HTTPException(404,'Project not found')
    user=await current_user(request,telegram_id) if telegram_id else None
    if telegram_id and not can_view_project(user,project,s(request)): raise HTTPException(403,'No access')
    tasks, passport, team = await asyncio.gather(
        st(request).list_tasks_for_project(project_id),
        st(request).get_passport(project_id),
        st(request).list_project_team(project_id),
    )
    return {'project':project.model_dump(), 'tasks':[t.model_dump() for t in tasks], 'passport':passport, 'team':team}

@router.get('/reports/periods')
async def report_periods(request:Request, telegram_id:int):
    user=await current_user(request,telegram_id)
    if not user: raise HTTPException(403,'No access')
    current, periods = await asyncio.gather(
        st(request).get_current_report_period(),
        st(request).list_report_periods(),
    )
    return {'current': current, 'periods': periods}
@router.post('/projects/{project_id}/passport')
async def save_passport(project_id:int, payload:PassportSaveRequest, request:Request):
    project=await st(request).get_project(project_id); user=await current_user(request,payload.telegram_id)
    if not project: raise HTTPException(404,'Project not found')
    if not can_edit_passport(user,project,s(request)): raise HTTPException(403,'No passport edit rights')
    team=await st(request).list_project_team(project_id)
    if not team:
        raise HTTPException(400,'Сначала сформируйте команду проекта')
    current=await st(request).get_passport(project_id); version=int(current['current_version'])+1 if current else 1
    fields=dict(payload.fields or {})
    stage=normalize_project_stage(fields.get('project_status'))
    if stage:
        fields['project_status']=STAGE_TO_LABEL.get(stage, fields.get('project_status'))
        await st(request).update_project_meta(project_id, {'project_stage': stage})
        project=await st(request).get_project(project_id) or project
    docx_url, provider_id=await DocumentService(s(request)).generate_passport_docx(project,fields,team,version,payload.telegram_id)
    passport=await st(request).save_passport(project_id,payload.telegram_id,fields,docx_url,payload.change_comment)
    await st(request).save_generated_document({'document_type':'passport_docx','bitrix_project_id':project_id,'template_id':'missing_frame_project_passport_template_docx','provider':'python-docx','provider_document_id':provider_id,'file_url':docx_url,'storage_path':docx_url,'created_by':payload.telegram_id})
    return {'ok':True,'passport':passport,'docx_url':docx_url}
@router.post('/projects/{project_id}/team')
async def save_team(project_id:int, payload:ProjectTeamSaveRequest, request:Request):
    project=await st(request).get_project(project_id); user=await current_user(request,payload.telegram_id)
    if not project: raise HTTPException(404,'Project not found')
    if not can_manage_team(user,project,s(request)): raise HTTPException(403,'No team rights')
    members=[]
    seen=set()
    # Preset roles are used by the Mini App dropdown, but custom roles are allowed
    # through the "Другая" option. This keeps already saved custom roles editable.
    raw_members=[]
    bitrix_ids=[]
    for item in payload.members:
        m=item.model_dump()
        role = str(m.get('project_role') or '').strip()
        if role == ('реже' + 'сер'):
            role = 'режиссер'
        if not role:
            raise HTTPException(400, 'Укажите роль для каждого сотрудника')
        if len(role) > 80:
            raise HTTPException(400, 'Роль не должна быть длиннее 80 символов')
        m['project_role'] = role
        bitrix_user_id = int(m.get('bitrix_user_id') or 0)
        if not bitrix_user_id or bitrix_user_id in seen:
            continue
        seen.add(bitrix_user_id)
        m['bitrix_user_id'] = bitrix_user_id
        raw_members.append(m)
        bitrix_ids.append(bitrix_user_id)
    users_by_id=await st(request).get_users_by_bitrix_ids(bitrix_ids)
    for m in raw_members:
        db_user=users_by_id.get(int(m['bitrix_user_id']))
        if not db_user or not db_user.is_active:
            raise HTTPException(400, f'Сотрудник Bitrix ID {m["bitrix_user_id"]} не найден в базе бота. Запустите синхронизацию пользователей из Bitrix.')
        members.append(m)
    if not members:
        raise HTTPException(400,'Команда не может быть пустой')
    # Notify only users whose membership changed.
    # Existing team members must not receive another "added" notification when the team is edited.
    old_team = await st(request).list_project_team(project_id)
    old_by_bitrix_id = {int(m['bitrix_user_id']): m for m in old_team if m.get('bitrix_user_id')}
    new_by_bitrix_id = {int(m['bitrix_user_id']): m for m in members if m.get('bitrix_user_id')}
    old_ids = set(old_by_bitrix_id)
    new_ids = set(new_by_bitrix_id)
    added_ids = new_ids - old_ids
    removed_ids = old_ids - new_ids

    await st(request).save_project_team(project_id,members,payload.telegram_id)

    notifier=request.app.state.notifier
    if added_ids:
        users_by_id=await st(request).get_users_by_bitrix_ids(list(added_ids))
        for bid in added_ids:
            m = new_by_bitrix_id[bid]
            u=users_by_id.get(bid)
            await notifier.notify_team_member(u.telegram_id if u else None, project.title, m['project_role'], user.full_name if user else None, m.get('responsibility_comment'))
    for bid in removed_ids:
        old_member = old_by_bitrix_id[bid]
        await notifier.notify_team_member_removed(old_member.get('telegram_id'), project.title, old_member.get('project_role'), user.full_name if user else None)
    return {'ok':True,'team':await st(request).list_project_team(project_id)}
@router.get('/projects/{project_id}/team')
async def team(project_id:int, request:Request, telegram_id:int):
    project=await st(request).get_project(project_id); user=await current_user(request,telegram_id)
    if not can_view_project(user,project,s(request)): raise HTTPException(403,'No access')
    return {'team':await st(request).list_project_team(project_id)}
@router.post('/projects/{project_id}/responsible')
async def assign_project_responsible(project_id:int, payload:ProjectResponsibleAssignRequest, request:Request):
    project=await st(request).get_project(project_id); user=await current_user(request,payload.telegram_id)
    if not project: raise HTTPException(404,'Project not found')
    if not can_assign_project_responsible(user,project,s(request)): raise HTTPException(403,'No responsible assignment rights')
    target=await st(request).get_user_by_bitrix(payload.target_bitrix_user_id)
    if not target or not target.is_active: raise HTTPException(400,'Сотрудник не найден или неактивен')
    updated=await st(request).set_project_responsible(project_id,payload.target_bitrix_user_id,payload.telegram_id,payload.comment)
    if not updated: raise HTTPException(404,'Project not found')
    await request.app.state.notifier.notify_project_responsible(target.telegram_id, project.title, user.full_name if user else None, payload.comment)
    return {'ok':True,'project':updated.model_dump()}

@router.post('/meetings')
async def create_meeting(payload:MeetingCreateRequest, request:Request):
    user=await current_user(request,payload.telegram_id)
    if not user: raise HTTPException(403,'No access')
    project=None
    project_id=payload.project_id
    if project_id:
        project=await st(request).get_project(project_id)
        if not project: raise HTTPException(404,'Project not found')
        if not can_view_project(user,project,s(request)): raise HTTPException(403,'No access to selected project')
    kind=(payload.kind or '').strip().lower()
    if kind not in {'call','meeting'}: raise HTTPException(400,'kind must be call or meeting')
    if kind == 'meeting' and not (payload.location or '').strip(): raise HTTPException(400,'Для встречи нужно указать место')
    if not payload.starts_at: raise HTTPException(400,'Укажите дату и время')
    if not (payload.description or '').strip(): raise HTTPException(400,'Укажите описание')

    users = await st(request).list_users() if payload.all_employees else list((await st(request).get_users_by_bitrix_ids(payload.participant_bitrix_user_ids)).values())
    users=[u for u in users if u and u.is_active and u.bitrix_user_id]
    # The organizer must also receive a notification and see the meeting in profile,
    # even if they did not select themselves in the participants list.
    if user and user.is_active and user.bitrix_user_id:
        by_bitrix={int(u.bitrix_user_id):u for u in users if u and u.bitrix_user_id}
        by_bitrix[int(user.bitrix_user_id)] = user
        users=list(by_bitrix.values())
    if not users: raise HTTPException(400,'Выберите хотя бы одного сотрудника')
    participants=[{'id':u.bitrix_user_id,'telegram_id':u.telegram_id,'name':u.full_name,'username':u.telegram_username} for u in users]
    title='Встреча' if kind == 'meeting' else 'Созвон'
    project_title=project.title if project else 'Общая встреча / созвон'
    meeting=await st(request).save_local_meeting(project_id,title,kind,payload.starts_at,payload.description,payload.location if kind=='meeting' else None,user.bitrix_user_id if user else None,participants)
    notifier=request.app.state.notifier
    # Telegram sends are network-bound; run them concurrently to avoid waiting N seconds.
    await asyncio.gather(*[notifier.notify_meeting_created(u.telegram_id, project_title, kind, payload.starts_at, payload.description, payload.location if kind=='meeting' else None) for u in users], return_exceptions=True)
    try:
        await push_google_entity(s(request), st(request), 'meeting', str(meeting.bitrix_event_id))
    except Exception as exc:
        print(f'Google calendar immediate push after meeting create failed: {type(exc).__name__}: {exc}')
    return {'ok':True,'meeting':meeting.model_dump(), 'notified':len(users)}

@router.post('/projects/{project_id}/meeting')
async def create_project_meeting(project_id:int, payload:MeetingCreateRequest, request:Request):
    project=await st(request).get_project(project_id); user=await current_user(request,payload.telegram_id)
    if not project: raise HTTPException(404,'Project not found')
    if not can_schedule_project_meeting(user,project,s(request)): raise HTTPException(403,'No meeting scheduling rights')
    kind=(payload.kind or '').strip().lower()
    if kind not in {'call','meeting'}: raise HTTPException(400,'kind must be call or meeting')
    if kind == 'meeting' and not (payload.location or '').strip(): raise HTTPException(400,'Для встречи нужно указать место')
    if not payload.starts_at: raise HTTPException(400,'Укажите дату и время')
    if not (payload.description or '').strip(): raise HTTPException(400,'Укажите описание')

    users = await st(request).list_users() if payload.all_employees else list((await st(request).get_users_by_bitrix_ids(payload.participant_bitrix_user_ids)).values())
    users=[u for u in users if u and u.is_active and u.bitrix_user_id]
    # The organizer must also receive a notification and see the meeting in profile,
    # even if they did not select themselves in the participants list.
    if user and user.is_active and user.bitrix_user_id:
        by_bitrix={int(u.bitrix_user_id):u for u in users if u and u.bitrix_user_id}
        by_bitrix[int(user.bitrix_user_id)] = user
        users=list(by_bitrix.values())
    if not users: raise HTTPException(400,'Выберите хотя бы одного сотрудника')
    participants=[{'id':u.bitrix_user_id,'telegram_id':u.telegram_id,'name':u.full_name,'username':u.telegram_username} for u in users]
    title='Встреча' if kind == 'meeting' else 'Созвон'
    meeting=await st(request).save_local_meeting(project_id,title,kind,payload.starts_at,payload.description,payload.location if kind=='meeting' else None,user.bitrix_user_id if user else None,participants)
    notifier=request.app.state.notifier
    await asyncio.gather(*[notifier.notify_meeting_created(u.telegram_id, project.title, kind, payload.starts_at, payload.description, payload.location if kind=='meeting' else None) for u in users], return_exceptions=True)
    try:
        await push_google_entity(s(request), st(request), 'meeting', str(meeting.bitrix_event_id))
    except Exception as exc:
        print(f'Google calendar immediate push after project meeting create failed: {type(exc).__name__}: {exc}')
    return {'ok':True,'meeting':meeting.model_dump(), 'notified':len(users)}

@router.post('/meetings/{event_id:path}/cancel')
async def cancel_meeting(event_id:str, payload:MeetingCancelRequest, request:Request):
    user=await current_user(request,payload.telegram_id)
    if not user: raise HTTPException(403,'No access')
    meeting=await st(request).get_meeting_by_event_id(event_id)
    if not meeting: raise HTTPException(404,'Meeting not found')
    if str((meeting.raw_json or {}).get('status') or '').lower() == 'cancelled':
        return {'ok': True, 'already_cancelled': True}
    if not user.bitrix_user_id or int(meeting.organizer_bitrix_user_id or 0) != int(user.bitrix_user_id):
        raise HTTPException(403,'Отменить встречу или созвон может только тот, кто назначил событие')
    project=None
    if meeting.bitrix_project_id:
        project=await st(request).get_project(int(meeting.bitrix_project_id))
    project_title=project.title if project else 'Общая встреча / созвон'
    kind=(meeting.raw_json or {}).get('kind') or ('meeting' if meeting.location else 'call')
    cancelled=await st(request).cancel_local_meeting(event_id, payload.telegram_id, user.bitrix_user_id)
    notifier=getattr(request.app.state, 'notifier', None)
    if notifier:
        ids=[]; seen=set()
        for x in meeting.participants_json or []:
            tg=x.get('telegram_id') if isinstance(x,dict) else None
            if tg and int(tg) not in seen:
                seen.add(int(tg)); ids.append(int(tg))
        await asyncio.gather(*[notifier.notify_meeting_cancelled(tg, project_title, kind, meeting.starts_at, meeting.description, user.full_name if user else None) for tg in ids], return_exceptions=True)
    try:
        await delete_google_entity(s(request), st(request), 'meeting', str(event_id))
    except Exception as exc:
        print(f'Google calendar cleanup after meeting cancel failed: {type(exc).__name__}: {exc}')
    return {'ok': True, 'meeting': cancelled.model_dump() if cancelled else None}

@router.post('/projects/{project_id}/tasks')
async def create_task(project_id:int, payload:TaskCreateRequest, request:Request):
    project=await st(request).get_project(project_id); user=await current_user(request,payload.telegram_id)
    if not project: raise HTTPException(404,'Project not found')
    if not user or not user.bitrix_user_id or not can_create_project_task(user,project,s(request)): raise HTTPException(403,'No task creation rights')
    task=await bx(request).create_task(payload, creator_bitrix_id=user.bitrix_user_id); await st(request).upsert_task(task)
    responsible=await st(request).get_user_by_bitrix(payload.responsible_bitrix_user_id); await request.app.state.notifier.notify_task_created(responsible.telegram_id if responsible else None, project.title, payload.title, payload.deadline)
    try:
        await push_google_entity(s(request), st(request), 'task', str(task.bitrix_task_id))
    except Exception as exc:
        print(f'Google calendar immediate push after task create failed: {type(exc).__name__}: {exc}')
    return {'ok':True,'task':task.model_dump()}
@router.post('/admin/calendar-sync')
async def create_calendar_sync(payload:CalendarSyncCreateRequest, request:Request):
    actor=await current_user(request,payload.telegram_id)
    if not is_admin(actor,s(request)): raise HTTPException(403,'No admin rights')
    provider=(payload.provider or '').strip().lower()
    if provider not in {'apple','google'}: raise HTTPException(400,'provider must be apple or google')
    if provider == 'google' and (not s(request).GOOGLE_CLIENT_ID or not s(request).GOOGLE_CLIENT_SECRET or not s(request).GOOGLE_REDIRECT_URI):
        raise HTTPException(400,'Google OAuth settings are not configured')
    data={
        'created_by_telegram_id': payload.telegram_id,
        'provider': provider,
        'title': payload.title or 'Missing Frame',
        'selected_bitrix_user_ids': payload.selected_bitrix_user_ids,
        'selected_telegram_ids': payload.selected_telegram_ids,
        'include_meetings': payload.include_meetings,
        'include_tasks': payload.include_tasks,
        'apple_token': new_ics_token() if provider == 'apple' else None,
        'google_calendar_id': getattr(s(request), 'GOOGLE_CALENDAR_DEFAULT_ID', None) or 'primary',
        'google_tokens_json': {},
        'status': 'created' if provider == 'apple' else 'awaiting_oauth',
    }
    sync=await st(request).create_calendar_sync(data)
    if provider == 'apple':
        base=s(request).PUBLIC_BASE_URL.rstrip('/')
        return {'ok': True, 'sync': sync, 'ics_url': f'{base}/api/calendar/apple/{sync["apple_token"]}.ics'}
    return {'ok': True, 'sync': sync, 'auth_url': build_google_auth_url(s(request), int(sync['id']))}

@router.get('/admin/calendar-sync')
async def list_calendar_syncs_api(request:Request, telegram_id:int):
    actor=await current_user(request,telegram_id)
    if not is_admin(actor,s(request)): raise HTTPException(403,'No admin rights')
    return {'syncs': await st(request).list_calendar_syncs()}

@router.post('/admin/calendar-sync/{sync_id}/google/push')
async def push_google_calendar_sync(sync_id:int, request:Request, telegram_id:int):
    actor=await current_user(request,telegram_id)
    if not is_admin(actor,s(request)): raise HTTPException(403,'No admin rights')
    sync=await st(request).get_calendar_sync(sync_id)
    if not sync: raise HTTPException(404,'Calendar sync not found')
    if sync.get('provider') != 'google': raise HTTPException(400,'Not a Google sync')
    return await push_google_sync(s(request), st(request), sync)

@router.get('/calendar/apple/{token}.ics')
async def apple_calendar_feed(token:str, request:Request):
    clean=token[:-4] if token.endswith('.ics') else token
    sync=await st(request).get_calendar_sync_by_token(clean)
    if not sync: raise HTTPException(404,'Calendar feed not found')
    content=await build_ics(st(request), s(request), sync)
    return PlainTextResponse(content, media_type='text/calendar; charset=utf-8')

@router.get('/calendar/google/oauth/callback')
async def google_calendar_oauth_callback(request:Request, code:str|None=None, state:str|None=None, error:str|None=None):
    if error:
        return HTMLResponse(f'<h3>Google OAuth error</h3><p>{error}</p>')
    if not code or not state:
        raise HTTPException(400,'Missing code/state')
    sync=await st(request).get_calendar_sync(int(state))
    if not sync: raise HTTPException(404,'Calendar sync not found')
    tokens=await exchange_google_code(s(request), code)
    sync=await st(request).update_calendar_sync_tokens(int(state), tokens, status='connected')
    try:
        result=await push_google_sync(s(request), st(request), sync)
    except Exception as exc:
        result={'ok': False, 'error': f'{type(exc).__name__}: {exc}'}
    return HTMLResponse('<h3>Google Calendar подключен</h3><p>Можно вернуться в Telegram.</p><pre>'+str(result)+'</pre>')

@router.get('/users')
async def users(request:Request, telegram_id:int|None=None):
    if telegram_id:
        user=await current_user(request,telegram_id)
        if not user: raise HTTPException(403,'No access')
    return {'users':[u.model_dump() for u in await st(request).list_users()]}
@router.post('/admin/roles')
async def assign_role(payload:RoleAssignRequest, request:Request):
    actor=await current_user(request,payload.telegram_id)
    if not is_admin(actor,s(request)): raise HTTPException(403,'No admin rights')
    await st(request).set_user_role(payload.target_bitrix_user_id,payload.role,payload.direction,payload.telegram_id,payload.comment)
    return {'ok':True}
@router.post('/reports/weekly')
async def save_weekly_report(payload:WeeklyReportRequest, request:Request):
    user=await current_user(request,payload.telegram_id)
    if not user: raise HTTPException(403,'No access')
    report=await st(request).save_weekly_report(payload.telegram_id,payload.period,{'direction':payload.direction or user.production_direction,'projects':payload.projects,'done':payload.done,'todo':payload.todo,'learned':payload.learned})
    return {'ok':True,'report':report}
@router.get('/reports/weekly')
async def list_weekly_reports(request:Request, telegram_id:int, period:str|None=None):
    user=await current_user(request,telegram_id)
    if not is_admin(user,s(request)): raise HTTPException(403,'No access')
    return {'period':period or week_key(), 'reports':await st(request).list_weekly_reports(period)}
@router.get('/reports/status')
async def report_status(request:Request, telegram_id:int, period:str|None=None):
    user=await current_user(request,telegram_id)
    if not is_admin(user,s(request)): raise HTTPException(403,'No access')
    p=period or week_key(); return {'period':p,'status':await st(request).list_report_status(p)}
@router.get('/users/{telegram_id}/tasks')
async def my_tasks(telegram_id:int, request:Request):
    user=await current_user(request,telegram_id)
    if not user: raise HTTPException(403,'No access')
    return {'tasks':[t.model_dump() for t in await st(request).list_tasks_for_user(telegram_id)]}

@router.get('/meetings')
async def list_meetings(request:Request, telegram_id:int):
    user=await current_user(request,telegram_id)
    if not user: raise HTTPException(403,'No access')
    items=await st(request).list_open_meetings()
    meetings_data=await enrich_meetings_with_projects(request, items)
    for m in meetings_data:
        m['can_cancel']=bool(user.bitrix_user_id and int(m.get('organizer_bitrix_user_id') or 0)==int(user.bitrix_user_id))
    return {'meetings': meetings_data}

@router.get('/users/{telegram_id}/meetings')
async def my_meetings(telegram_id:int, request:Request):
    user=await current_user(request,telegram_id)
    if not user: raise HTTPException(403,'No access')
    meetings_data=await enrich_meetings_with_projects(request, await st(request).list_meetings_for_user(telegram_id))
    for m in meetings_data:
        m['can_cancel']=bool(user.bitrix_user_id and int(m.get('organizer_bitrix_user_id') or 0)==int(user.bitrix_user_id))
    return {'meetings': meetings_data}

@router.post('/users/{telegram_id}/tasks/{task_id}/complete')
async def complete_my_task(telegram_id:int, task_id:int, request:Request):
    user=await current_user(request,telegram_id)
    if not user: raise HTTPException(403,'No access')
    tasks=await st(request).list_tasks_for_user(telegram_id)
    task=next((t for t in tasks if int(t.bitrix_task_id)==int(task_id)), None)
    if not task: raise HTTPException(404,'Task not found')
    bitrix_ok = await bx(request).complete_task(task_id)
    await st(request).complete_task_local(task_id, telegram_id)
    return {'ok': True, 'bitrix_updated': bitrix_ok}
