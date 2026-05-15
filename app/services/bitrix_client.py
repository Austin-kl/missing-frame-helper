from __future__ import annotations
from typing import Any
import time
import httpx
from app.config import Settings
from app.models import User, Project, Task, TaskCreateRequest
from app.utils import clean_username

class BitrixAPIError(RuntimeError):
    def __init__(self, method: str, status_code: int | None = None, message: str = '', *, retry_after: int | None = None):
        self.method = method
        self.status_code = status_code
        self.retry_after = retry_after
        super().__init__(f'Bitrix {method}: {message}')

class BitrixAuthError(BitrixAPIError):
    pass

class BitrixClient:
    def __init__(self, settings: Settings):
        self.settings = settings
        self.base = (settings.BITRIX_WEBHOOK_URL or '').strip().strip('\"').strip("'").rstrip('/') + '/'
        self.portal = (settings.BITRIX_PORTAL_URL or '').strip().strip('\"').strip("'").rstrip('/')
        self._client: httpx.AsyncClient | None = None
        self._method_backoff_until: dict[str, float] = {}

    def _configured(self) -> bool:
        return bool(self.base and self.base != '/')

    async def _http(self) -> httpx.AsyncClient:
        if self._client is None or self._client.is_closed:
            self._client = httpx.AsyncClient(timeout=httpx.Timeout(20.0, connect=8.0))
        return self._client

    async def close(self) -> None:
        if self._client and not self._client.is_closed:
            await self._client.aclose()

    @staticmethod
    def _compact_html(text: str) -> str:
        compact = ' '.join((text or '').replace('\n', ' ').replace('\r', ' ').split())
        return compact[:220]

    async def call_raw(self, method: str, payload: dict[str, Any] | None = None) -> dict[str, Any]:
        if not self._configured():
            return {'result': None}

        # Bitrix Cloud иногда отвечает 403 HTML-страницей nginx вместо JSON.
        # Без backoff бот каждую минуту повторяет тот же запрос, засоряет лог
        # и замедляет обработку Telegram-событий.
        now = time.monotonic()
        if self._method_backoff_until.get(method, 0) > now:
            wait = int(self._method_backoff_until[method] - now)
            raise BitrixAuthError(method, 403, f'API temporarily skipped after previous 403; retry in {wait}s', retry_after=wait)

        client = await self._http()
        url = f'{self.base}{method}.json'
        try:
            r = await client.post(url, json=payload or {})
        except httpx.HTTPError as exc:
            raise BitrixAPIError(method, None, f'network error: {type(exc).__name__}: {exc}') from exc

        try:
            data = r.json()
        except Exception as exc:
            snippet = self._compact_html(r.text)
            if r.status_code in {401, 403}:
                self._method_backoff_until[method] = time.monotonic() + 600
                raise BitrixAuthError(method, r.status_code, f'HTTP {r.status_code}; non-json response from Bitrix/nginx: {snippet}', retry_after=600) from exc
            raise BitrixAPIError(method, r.status_code, f'HTTP {r.status_code}; non-json response: {snippet}') from exc

        if r.status_code in {401, 403} or data.get('error') in {'insufficient_scope', 'INVALID_CREDENTIALS', 'expired_token', 'ACCESS_DENIED', 'user_access_error'}:
            self._method_backoff_until[method] = time.monotonic() + 600
            raise BitrixAuthError(method, r.status_code, f'{data}', retry_after=600)
        if r.status_code >= 400 or 'error' in data:
            raise BitrixAPIError(method, r.status_code, f'{data}')
        return data

    async def call(self, method: str, payload: dict[str, Any] | None = None):
        data = await self.call_raw(method, payload)
        return data.get('result')

    def _extract_telegram_username(self, u: dict[str, Any]) -> str | None:
        direct = u.get(self.settings.BITRIX_TELEGRAM_FIELD) or u.get('UF_USR_TELEGRAM_USERNAME')
        username = clean_username(str(direct)) if direct else None
        if username:
            return username

        for key in ('PERSONAL_WWW', 'WORK_WWW', 'UF_TELEGRAM', 'UF_TELEGRAM_USERNAME'):
            username = clean_username(u.get(key))
            if username:
                return username

        for key, value in (u or {}).items():
            if value is None:
                continue
            values = value if isinstance(value, list) else [value]
            for item in values:
                if isinstance(item, str):
                    cleaned = clean_username(item)
                    if cleaned and ('telegram' in key.lower() or 't.me/' in item.lower() or item.startswith('@')):
                        return cleaned
                elif isinstance(item, dict):
                    for nested in item.values():
                        if isinstance(nested, str):
                            cleaned = clean_username(nested)
                            if cleaned and ('telegram' in key.lower() or 't.me/' in nested.lower() or nested.startswith('@')):
                                return cleaned
        return None


    @staticmethod
    def _normalize_text(value: Any) -> str:
        return ' '.join(str(value or '').replace('+', ' ').replace('(', ' ').replace(')', ' ').replace('-', ' ').split()).lower()

    @staticmethod
    def _clean_phone_digits(value: Any) -> str:
        return ''.join(ch for ch in str(value or '') if ch.isdigit())

    def _department_name_from_raw_user(self, u: dict[str, Any] | None) -> str | None:
        """Extract a human-readable department name from Bitrix user payload.

        Bitrix can expose the department differently depending on portal settings:
        sometimes it is an ID list in UF_DEPARTMENT, sometimes a text field like
        WORK_DEPARTMENT, and sometimes a list/dict with NAME/title. This helper
        never returns a raw numeric ID as a department name.
        """
        if not u:
            return None

        text_keys = (
            'WORK_DEPARTMENT', 'UF_DEPARTMENT_NAME', 'DEPARTMENT_NAME',
            'DEPARTMENT', 'UF_DEPARTMENT_TEXT', 'UF_DEPARTMENT_TITLE',
        )
        for key in text_keys:
            value = u.get(key)
            if isinstance(value, str):
                value = value.strip()
                if value and not value.isdigit():
                    return value

        value = u.get('UF_DEPARTMENT')
        values = value if isinstance(value, list) else [value]
        for item in values:
            if isinstance(item, dict):
                for name_key in ('NAME', 'name', 'TITLE', 'title', 'VALUE', 'value'):
                    name = item.get(name_key)
                    if isinstance(name, str):
                        name = name.strip()
                        if name and not name.isdigit():
                            return name
            elif isinstance(item, str):
                item = item.strip()
                if item and not item.isdigit():
                    return item
        return None

    def _infer_department_from_known_structure(self, u: dict[str, Any] | None = None, full_name: str | None = None, phone: str | None = None) -> str | None:
        """Last-resort fallback based on the approved Missing Frame production structure.

        This is used only when Bitrix does not return a readable department name
        or the webhook scope blocks user.get / department.get. It prevents the
        profile from showing a department ID or '-' for known production members.
        """
        u = u or {}
        name_source = full_name or ' '.join([str(u.get('LAST_NAME') or ''), str(u.get('NAME') or ''), str(u.get('SECOND_NAME') or '')]) or str(u.get('EMAIL') or '')
        text = self._normalize_text(name_source)
        phone_digits = self._clean_phone_digits(phone or u.get('PERSONAL_MOBILE') or u.get('WORK_PHONE') or u.get('PERSONAL_PHONE'))

        known = [
            (('гиззатов', 'антон'), 'Руководство продакшена'),
            (('гимадинов', 'александр'), 'Техническое направление'),
            (('беликова', 'анна'), 'Креативное направление'),
            (('евтеева', 'екатерина'), 'Маркетинговое направление'),
            (('бриевская', 'анастасия'), 'Креативное направление'),
            (('корнилова', 'валерия'), 'Креативное направление'),
            (('мишкина', 'елизавета'), 'Креативное направление'),
            (('киреева', 'снежана'), 'Креативное направление'),
            (('пономарев', 'никита'), 'Креативное направление'),
            (('богданов', 'егор'), 'Техническое направление'),
            (('яковлев', 'ростислав'), 'Техническое направление'),
            (('шелевич', 'эвелина'), 'Маркетинговое направление'),
            (('кошлакова', 'анастасия'), 'Маркетинговое направление'),
            (('надин', 'александр'), 'Маркетинговое направление'),
        ]
        for tokens, department in known:
            if all(token in text for token in tokens):
                return department

        phone_map = {
            '79000272774': 'Руководство продакшена',
            '79221003230': 'Техническое направление',
            '79168492232': 'Креативное направление',
            '79060191042': 'Маркетинговое направление',
            '79255511381': 'Креативное направление',
            '79995672513': 'Креативное направление',
            '79236895254': 'Креативное направление',
            '79777198142': 'Креативное направление',
            '89192307313': 'Креативное направление',
            '79267126567': 'Техническое направление',
            '79032109055': 'Техническое направление',
            '79529628430': 'Маркетинговое направление',
            '79851225581': 'Маркетинговое направление',
            '79530336621': 'Маркетинговое направление',
        }
        if phone_digits in phone_map:
            return phone_map[phone_digits]
        if phone_digits.startswith('8') and ('7' + phone_digits[1:]) in phone_map:
            return phone_map['7' + phone_digits[1:]]
        return None

    async def resolve_department_name_for_user(self, user: User) -> str | None:
        """Resolve and return a readable department name for one linked user.

        Order:
        1) already saved readable department_name;
        2) raw Bitrix user fields stored in DB;
        3) Bitrix user.get / department.get if webhook has permissions;
        4) approved Missing Frame structure fallback.
        """
        if user.department_name and not str(user.department_name).strip().isdigit():
            return user.department_name

        raw = user.raw_json or {}
        raw_name = self._department_name_from_raw_user(raw)
        if raw_name:
            return raw_name

        dep_id = user.bitrix_department_id
        if not dep_id and isinstance(raw.get('UF_DEPARTMENT'), list) and raw.get('UF_DEPARTMENT'):
            try:
                dep_id = int(raw['UF_DEPARTMENT'][0])
            except Exception:
                dep_id = None

        if dep_id:
            departments = await self._department_map()
            if departments.get(int(dep_id)):
                return departments[int(dep_id)]

        if user.bitrix_user_id:
            try:
                data = await self.call_raw('user.get', {'FILTER': {'ID': int(user.bitrix_user_id)}})
                result = data.get('result') or []
                item = result[0] if isinstance(result, list) and result else None
                if item:
                    name = self._department_name_from_raw_user(item)
                    if name:
                        return name
                    dep = None
                    if isinstance(item.get('UF_DEPARTMENT'), list) and item.get('UF_DEPARTMENT'):
                        dep = int(item['UF_DEPARTMENT'][0])
                    if dep:
                        departments = await self._department_map()
                        if departments.get(dep):
                            return departments[dep]
                    inferred = self._infer_department_from_known_structure(item)
                    if inferred:
                        return inferred
            except Exception:
                pass

        return self._infer_department_from_known_structure(raw, full_name=user.full_name, phone=user.phone)

    async def _department_map(self) -> dict[int, str]:
        """Best-effort Bitrix department id -> department name map.

        If the webhook scope/tariff does not allow department.get, the bot
        still works and shows the numeric department id.
        """
        try:
            result = await self.call('department.get', {}) or []
        except Exception:
            return {}
        if isinstance(result, dict):
            items = list(result.values())
        else:
            items = result
        mapping: dict[int, str] = {}
        for item in items or []:
            try:
                did = int(item.get('ID') or item.get('id'))
                name = item.get('NAME') or item.get('name')
                if name:
                    mapping[did] = str(name)
            except Exception:
                continue
        return mapping

    async def list_users(self) -> list[User]:
        all_items: list[dict[str, Any]] = []
        start: int | None = 0
        while True:
            payload: dict[str, Any] = {'FILTER': {'ACTIVE': True}}
            if start is not None:
                payload['start'] = start
            data = await self.call_raw('user.get', payload)
            result = data.get('result') or []
            if isinstance(result, list):
                all_items.extend(result)
            next_value = data.get('next')
            if next_value is None:
                break
            start = int(next_value)

        departments = await self._department_map()
        users = []
        for u in all_items:
            username = self._extract_telegram_username(u)
            dep = None
            if isinstance(u.get('UF_DEPARTMENT'), list) and u.get('UF_DEPARTMENT'):
                dep = int(u['UF_DEPARTMENT'][0])
            users.append(User(
                bitrix_user_id=int(u['ID']),
                telegram_username=username,
                full_name=' '.join([u.get('NAME',''), u.get('LAST_NAME','')]).strip() or u.get('EMAIL'),
                email=u.get('EMAIL'),
                phone=u.get('PERSONAL_MOBILE') or u.get('WORK_PHONE'),
                bitrix_department_id=dep,
                department_name=((departments.get(dep) if dep else None) or self._department_name_from_raw_user(u) or self._infer_department_from_known_structure(u)),
                bitrix_position=u.get('WORK_POSITION'),
                raw_json=u,
            ))
        return users

    @staticmethod
    def _project_items_from_result(result: Any) -> list[dict[str, Any]]:
        if isinstance(result, dict):
            items = result.get('workgroups') or result.get('items') or result.get('groups') or result.get('result') or []
            if isinstance(items, dict):
                return list(items.values())
            if isinstance(items, list):
                return items
            return []
        if isinstance(result, list):
            return result
        return []

    def _map_project(self, p: dict[str, Any]) -> Project | None:
        raw_id = p.get('ID') or p.get('id')
        if raw_id is None:
            return None
        pid = int(raw_id)
        owner = p.get('OWNER_ID') or p.get('ownerId') or p.get('owner_id')
        members = p.get('MEMBERS') or p.get('members') or []
        type_value = str(p.get('TYPE') or p.get('type') or '').lower()
        project_flag = p.get('PROJECT') or p.get('project')
        closed = p.get('CLOSED') or p.get('closed')
        active = p.get('ACTIVE') or p.get('active')
        stage = 'active'
        if str(closed).upper() == 'Y' or str(active).upper() == 'N':
            stage = 'archived'
        status = 'active' if stage == 'active' else 'archived'
        url = f'{self.portal}/workgroups/group/{pid}/' if self.portal else None
        title = p.get('NAME') or p.get('name') or f'Project {pid}'
        return Project(
            bitrix_project_id=pid,
            title=title,
            description=p.get('DESCRIPTION') or p.get('description'),
            status=status,
            stage=stage,
            owner_bitrix_user_id=int(owner) if owner else None,
            responsible_bitrix_user_id=int(owner) if owner else None,
            members_json=members,
            project_deadline=p.get('PROJECT_DATE_FINISH') or p.get('projectDateFinish'),
            bitrix_url=url,
            raw_json=p,
        )

    async def _list_projects_socialnetwork(self) -> tuple[list[Project], dict[str, Any]]:
        collected: list[dict[str, Any]] = []
        debug: dict[str, Any] = {'method': 'socialnetwork.api.workgroup.list', 'pages': []}
        start: int | None = 0
        while True:
            payload: dict[str, Any] = {
                'filter': {'ACTIVE': 'Y'},
                'select': ['ID','ACTIVE','NAME','DESCRIPTION','CLOSED','VISIBLE','OPENED','PROJECT','TYPE','OWNER_ID','NUMBER_OF_MEMBERS','DATE_CREATE','DATE_UPDATE','DATE_ACTIVITY','PROJECT_DATE_START','PROJECT_DATE_FINISH'],
                'order': {'ID': 'DESC'},
                # If webhook user is admin, this disables permission filtering and returns all available groups/projects.
                'params': {'IS_ADMIN': 'Y'},
            }
            if start is not None:
                payload['start'] = start
            data = await self.call_raw('socialnetwork.api.workgroup.list', payload)
            result = data.get('result') or {}
            items = self._project_items_from_result(result)
            debug['pages'].append({'start': start, 'count': len(items), 'next': data.get('next') or (result.get('next') if isinstance(result, dict) else None), 'sample': items[:2]})
            collected.extend(items)
            next_value = data.get('next') or (result.get('next') if isinstance(result, dict) else None)
            if next_value is None:
                break
            start = int(next_value)
        projects = [x for x in (self._map_project(p) for p in collected) if x]
        return projects, debug

    async def _list_projects_sonet_group_get(self) -> tuple[list[Project], dict[str, Any]]:
        # Fallback for portals where the newer socialnetwork.api method returns empty.
        debug: dict[str, Any] = {'method': 'sonet_group.get', 'pages': []}
        collected: list[dict[str, Any]] = []
        payload = {
            'ORDER': {'ID': 'DESC'},
            'FILTER': {'ACTIVE': 'Y'},
        }
        try:
            result = await self.call('sonet_group.get', payload) or []
        except Exception as exc:
            debug['error'] = str(exc)
            return [], debug
        items = self._project_items_from_result(result)
        debug['pages'].append({'count': len(items), 'sample': items[:2]})
        collected.extend(items)
        projects = [x for x in (self._map_project(p) for p in collected) if x]
        return projects, debug

    async def _list_projects_user_groups(self) -> tuple[list[Project], dict[str, Any]]:
        # Fallback: groups/projects where the webhook owner is a member.
        debug: dict[str, Any] = {'method': 'sonet_group.user.groups'}
        try:
            result = await self.call('sonet_group.user.groups', {}) or []
        except Exception as exc:
            debug['error'] = str(exc)
            return [], debug
        items = self._project_items_from_result(result)
        debug['count'] = len(items)
        debug['sample'] = items[:2]
        projects = [x for x in (self._map_project(p) for p in items) if x]
        return projects, debug

    async def list_projects_with_debug(self) -> tuple[list[Project], list[dict[str, Any]]]:
        debug: list[dict[str, Any]] = []
        projects, d = await self._list_projects_socialnetwork()
        debug.append(d)
        if not projects:
            projects, d = await self._list_projects_sonet_group_get()
            debug.append(d)
        if not projects:
            projects, d = await self._list_projects_user_groups()
            debug.append(d)
        # De-duplicate.
        by_id = {p.bitrix_project_id: p for p in projects}
        return list(by_id.values()), debug

    async def list_projects(self) -> list[Project]:
        projects, _ = await self.list_projects_with_debug()
        return projects

    async def list_tasks(self) -> list[Task]:
        res = await self.call('tasks.task.list', {
            'filter': {},
            'select': ['ID','TITLE','DESCRIPTION','STATUS','DEADLINE','GROUP_ID','CREATED_BY','RESPONSIBLE_ID','ACCOMPLICES','AUDITORS','UF_TASK_STAGE','UF_TASK_TYPE','UF_TASK_IMPORTANCE','UF_TASK_NOTIFY_ENABLED']
        }) or {}
        items = res.get('tasks') or res.get('items') or []
        tasks=[]
        for t in items:
            tid=int(t.get('id') or t.get('ID'))
            gid=t.get('groupId') or t.get('GROUP_ID')
            resp=t.get('responsibleId') or t.get('RESPONSIBLE_ID')
            creator=t.get('createdBy') or t.get('CREATED_BY') or t.get('creatorId')
            tasks.append(Task(bitrix_task_id=tid, bitrix_project_id=int(gid) if gid else None, title=t.get('title') or t.get('TITLE') or f'Task {tid}', description=t.get('description') or t.get('DESCRIPTION'), status=str(t.get('status') or t.get('STATUS') or ''), deadline=t.get('deadline') or t.get('DEADLINE'), created_by_bitrix_user_id=int(creator) if creator else None, responsible_bitrix_user_id=int(resp) if resp else None, accomplices_json=t.get('accomplices') or t.get('ACCOMPLICES') or [], auditors_json=t.get('auditors') or t.get('AUDITORS') or [], task_stage=t.get('UF_TASK_STAGE'), task_type=t.get('UF_TASK_TYPE'), task_importance=t.get('UF_TASK_IMPORTANCE'), notify_enabled=str(t.get('UF_TASK_NOTIFY_ENABLED','1')) not in {'0','N','False'}, bitrix_url=f'{self.portal}/company/personal/user/{resp}/tasks/task/view/{tid}/' if self.portal and resp else None, raw_json=t))
        return tasks

    async def create_task(self, payload: TaskCreateRequest, creator_bitrix_id:int) -> Task:
        fields={'TITLE':payload.title,'DESCRIPTION':payload.description or '', 'RESPONSIBLE_ID':payload.responsible_bitrix_user_id, 'GROUP_ID':payload.project_id, 'CREATED_BY':creator_bitrix_id}
        if payload.deadline: fields['DEADLINE']=payload.deadline
        if payload.accomplices: fields['ACCOMPLICES']=payload.accomplices
        if payload.auditors: fields['AUDITORS']=payload.auditors
        if payload.task_importance:
            fields['UF_TASK_IMPORTANCE']=payload.task_importance
        fields['UF_TASK_NOTIFY_ENABLED']='1' if payload.notify_enabled else '0'
        res=await self.call('tasks.task.add', {'fields': fields}) or {}
        task_id=int((res.get('task') or {}).get('id') or res.get('id') or res)
        return Task(bitrix_task_id=task_id, bitrix_project_id=payload.project_id, title=payload.title, description=payload.description, responsible_bitrix_user_id=payload.responsible_bitrix_user_id, deadline=payload.deadline, accomplices_json=payload.accomplices, auditors_json=payload.auditors, task_stage=payload.task_stage, task_type=payload.task_type, task_importance=payload.task_importance, notify_enabled=payload.notify_enabled)

    async def complete_task(self, bitrix_task_id: int) -> bool:
        """Mark Bitrix task as completed.

        Different Bitrix portals accept either tasks.task.complete or
        tasks.task.update. We try both and return False only if both fail.
        """
        task_id = int(bitrix_task_id)
        try:
            await self.call('tasks.task.complete', {'taskId': task_id})
            return True
        except Exception:
            pass
        try:
            await self.call('tasks.task.update', {'taskId': task_id, 'fields': {'STATUS': 5}})
            return True
        except Exception:
            return False
