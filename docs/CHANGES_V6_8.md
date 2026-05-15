# v6.8 — meetings main menu + performance pass

## Functional changes

- The **Встречи / созвоны** action is now available from the main menu.
- The meeting/call button was removed from the project card.
- The meeting Mini App can now create:
  - a general call/meeting without project binding;
  - a call/meeting linked to a selected project.
- The Mini App loads available projects and employees in parallel.

## Performance changes

- Added short in-memory cache for hot DB reads:
  - current Telegram user;
  - users list;
  - projects list;
  - project card;
  - project team;
  - passport metadata;
  - user tasks;
  - user meetings.
- Cache is automatically invalidated after writes:
  - users/roles;
  - projects/project meta;
  - project responsible;
  - team updates;
  - passport generation;
  - tasks;
  - meetings.
- Project card loads passport/team in parallel.
- Profile loads projects/meetings/tasks in parallel.
- Meeting notifications are sent concurrently instead of one-by-one.
- `get_project()` now avoids a redundant join + two extra queries.
- Username lookup no longer scans the whole users table.

## Compatibility

- `.env` structure is unchanged.
- Existing project, passport, role, task and report behavior is preserved.
