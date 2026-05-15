# v6.5 — access, responsible, meetings, optimization

## Access logic
- Employees can open normal/current/completed projects.
- Discussion and approval projects are restricted to admins and assigned project responsible.
- Employees still cannot create/update passports unless they are assigned project responsible.
- Admins and direction admins can set or change project responsible from the project card.

## Project responsible
- Added Mini App: `/static/responsible.html`.
- Added API endpoint: `POST /api/projects/{project_id}/responsible`.
- Responsible is stored in the bot database and is not overwritten by normal Bitrix sync.
- New responsible gets a Telegram notification if their Telegram ID is linked.

## Meetings / calls
- Added project-card button: `Назначить встречу / созвон`.
- Added Mini App: `/static/meeting_create.html`.
- Added API endpoint: `POST /api/projects/{project_id}/meeting`.
- Supports:
  - type: call / meeting;
  - date and time;
  - description;
  - location for meeting;
  - selected employees or all employees;
  - Telegram notification to all participants.

## Optimization
- Project list query no longer does N+1 project_meta lookups.
- Team list query no longer does N+1 user lookups.
- Team save validates users in one DB request.
- `/api/projects/{project_id}` loads tasks/passport/team concurrently.
- Bitrix sync is protected against overlapping runs with an async lock.
- APScheduler now uses `max_instances=1` and `coalesce=True` for Bitrix sync.

## .env
No `.env` changes required.
