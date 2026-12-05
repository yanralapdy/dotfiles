---
name: clickup
description: Create, find, and update ClickUp tasks and subtasks across projects in the Premiro - Product workspace. Use when the user asks to log work in ClickUp, create a task or subtask, move a task's status, find a task by title, add a task to a backlog or active sprint, or mentions ClickUp.
---

# ClickUp (Multi-Project)

Manage tasks across all ClickUp spaces in the **Premiro - Product** workspace (`90182900013`).

## Auth

`CLICKUP_API_KEY` lives in `~/.secrets`. Source it in every command; never echo or print it:

```bash
source ~/.secrets && curl -s -H "Authorization: $CLICKUP_API_KEY" ...
```

Base URL: `https://api.clickup.com/api/v2`.

## Workflow

### 1. Always ask which project first
On **every invoke** of this skill, ask the user which project/ClickUp space the task belongs to before creating or modifying anything. Never assume a project from the current repo or an earlier turn.

- Show the active spaces from [REFERENCE.md](REFERENCE.md) (or re-discover live via `GET /team/90182900013/space?archived=false` if a new project may have been added).

### 2. Resolve target list & statuses
- Discover folders and lists for the chosen space (`GET /space/{space_id}/folder?archived=false` and `GET /space/{space_id}/list?archived=false`).
- Default new tasks to the project's **Backlog** list unless the user asks for the active sprint or another list.
- Sprint list IDs change every sprint — always discover them live and pick the list covering today; ask if ambiguous.
- Use the space's exact lowercase status strings (see [REFERENCE.md](REFERENCE.md)). Move a task to the stage actually reached (unverified code is `ready to test`, not `done`).

### 3. Write structured descriptions
Never create or advance a task with an empty or one-line description. Include only applicable sections, in order, as plain text (`\n` newlines in JSON):

- **Problem** — concrete observed symptom.
- **Root cause** — underlying mechanism (numbered if multiple).
- **Changes** — file-by-file what changed and why (name methods/classes).
- **New files** — any new files and the pattern they follow.
- **Verified** — exact checks run (lint, tests, DB/API) and results.
- **Not changed (intentional)** — deliberate scope exclusions and why.
- **To test** — concrete steps including the negative case.

If an existing task has an empty description, populate it before moving its status.

### 4. Custom fields & guardrails
- Inspect list custom fields (`GET /list/{list_id}/field`) when creating tasks in a project (PROSPER IDs are cached in [REFERENCE.md](REFERENCE.md)). Leave automation fields (`*_at`, `Tested by`, `Reviewed by`) untouched unless asked.
- Confirm before creating a task the user only mentioned in passing (avoid duplicates).
- Always report the resulting task ID and URL (`https://app.clickup.com/t/{TASK_ID}`).
- On a `404` for any cached ID, re-discover the space/folder/list structure live and inform the user.

## API recipes & workspace IDs

See [REFERENCE.md](REFERENCE.md) for active space IDs, discovery commands, CRUD recipes, and cached PROSPER IDs.
