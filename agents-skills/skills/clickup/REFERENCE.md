# ClickUp Reference — Premiro - Product

- **Workspace / Team ID:** `90182900013` (`Premiro - Product`)
- **Base URL:** `https://api.clickup.com/api/v2`
- **Task URL:** `https://app.clickup.com/t/{TASK_ID}`

## Active Spaces (snapshot — re-discover if a new project was added)

| Space | ID |
|---|---|
| PROSPER | `901812314876` |
| PARIS | `901812231249` |
| MOVIS | `901812290312` |
| WEB PREMIRO | `901812340158` |
| PREMIRO SITE | `901812467242` |
| CRIS | `901813567209` |
| Pekerjaan Rumah Dion | `901812108807` |

## Discovery Recipes

### List active spaces
```bash
source ~/.secrets && curl -s -H "Authorization: $CLICKUP_API_KEY" \
  "https://api.clickup.com/api/v2/team/90182900013/space?archived=false" \
  | python3 -c "import sys,json; [print(s['id'],'|',s['name']) for s in json.load(sys.stdin).get('spaces',[])]"
```

### List folders & folderless lists in a space
```bash
source ~/.secrets && curl -s -H "Authorization: $CLICKUP_API_KEY" \
  "https://api.clickup.com/api/v2/space/SPACE_ID/folder?archived=false" \
  | python3 -c "
import sys,json
for f in json.load(sys.stdin).get('folders',[]):
    print('FOLDER', f['id'], '|', f['name'])
    for l in f.get('lists',[]): print('  LIST', l['id'], '|', l['name'])"

source ~/.secrets && curl -s -H "Authorization: $CLICKUP_API_KEY" \
  "https://api.clickup.com/api/v2/space/SPACE_ID/list?archived=false" \
  | python3 -c "import sys,json; [print('LIST', l['id'], '|', l['name']) for l in json.load(sys.stdin).get('lists',[])]"
```

### List active sprint lists in a sprint folder
```bash
source ~/.secrets && curl -s -H "Authorization: $CLICKUP_API_KEY" \
  "https://api.clickup.com/api/v2/folder/SPRINT_FOLDER_ID/list?archived=false" \
  | python3 -c "import sys,json; [print(l['id'],'|',l['name']) for l in json.load(sys.stdin).get('lists',[])]"
```

### Inspect space statuses & list custom fields
```bash
source ~/.secrets && curl -s -H "Authorization: $CLICKUP_API_KEY" \
  "https://api.clickup.com/api/v2/space/SPACE_ID" \
  | python3 -c "import sys,json; print([s['status'] for s in json.load(sys.stdin).get('statuses',[])])"

source ~/.secrets && curl -s -H "Authorization: $CLICKUP_API_KEY" \
  "https://api.clickup.com/api/v2/list/LIST_ID/field" \
  | python3 -c "import sys,json; [print(f['id'],'|',f['name'],'|',f['type']) for f in json.load(sys.stdin).get('fields',[])]"
```

## Task CRUD Recipes

### Find a task by title (workspace-wide, including subtasks)
```bash
source ~/.secrets && curl -s -G -H "Authorization: $CLICKUP_API_KEY" \
  "https://api.clickup.com/api/v2/team/90182900013/task" \
  --data-urlencode "subtasks=true" --data-urlencode "include_closed=true" \
  | python3 -c "
import sys,json
q='SEARCH TEXT'.lower()
for t in json.load(sys.stdin).get('tasks',[]):
    if q in t['name'].lower():
        print(t['id'],'|',t['status']['status'],'|',t['name'],'| parent=',t.get('parent'))"
```
Add `--data-urlencode "page=N"` if paginated past 100 results (or filter with `--data-urlencode "space_ids[]=SPACE_ID"`).

### Create a task (or subtask with `"parent":"PARENT_TASK_ID"`)
```bash
source ~/.secrets && curl -s -X POST -H "Authorization: $CLICKUP_API_KEY" \
  -H "Content-Type: application/json" \
  "https://api.clickup.com/api/v2/list/LIST_ID/task" \
  -d '{"name":"Task title","description":"Problem\n...\n\nTo test\n...","status":"to do"}'
```

### Update status or description
```bash
source ~/.secrets && curl -s -X PUT -H "Authorization: $CLICKUP_API_KEY" \
  -H "Content-Type: application/json" \
  "https://api.clickup.com/api/v2/task/TASK_ID" \
  -d '{"status":"ready to test"}'
```

### Set a custom field
Set via `custom_fields` on create, or:
```bash
source ~/.secrets && curl -s -X POST -H "Authorization: $CLICKUP_API_KEY" \
  -H "Content-Type: application/json" \
  "https://api.clickup.com/api/v2/task/TASK_ID/field/FIELD_ID" \
  -d '{"value":"OPTION_OR_VALUE"}'
```

## Cached Project Reference: PROSPER (`901812314876`)

| Item | ID | Notes |
|---|---|---|
| Folder: Daily Todo | `901815852308` | |
| **List: Backlog** | `901820765935` | default target |
| Folder: Sprint Folder | `901816449474` | discover active sprint live |

**Statuses (lowercase):** `backlog` → `to do` → `in progress` → `ready to test` → `in test` → `ready to review` → `in staging` → `ready for production` → `in production` → `done`

**Work Type** (`4e06098b-c57e-42d7-9374-cd0755dd7a98`):
- `feature`: `bbf646d9-42a3-43a4-9bdf-9e196efcb842`
- `bug`: `46956ec0-3f39-4d66-99ea-8b9696a6e2d3`
- `chore`: `4f65f26d-72ed-4b06-9e13-378bfc0d816d`
- `refactor`: `6fef7bb2-93ac-4ae2-93a8-a38f85c516c3`
- `test`: `66be327d-c5c0-470f-8ca8-ceb93102d38d`
- `docs`: `de39e6b8-5da1-4783-bc0f-6d605945c624`

**Module** (`b48eb654-e9dc-401f-85a9-6e81d40c36cc`):
- `Endorsement`: `a2beee54-7b81-4223-acf9-8d2031405ff7`
- `DNCN`: `55a3e197-7079-401b-93fe-f8598f8acc6f`
- `Voucher`: `8b159bd7-5719-44c7-9f0c-6762867fae75`
- `Closing`: `8731e996-e580-4c51-bd10-7d87ffff6abd`
- `Team & Roles`: `b10b818b-25dc-4f19-8bd9-a63fb0318656`
- `Business Segment`: `9a2a0870-7334-437b-a181-be1f3cb524c7`
- `Print`: `7468888d-34be-44ff-9e7b-5898c9f5ce9e`
- `Other`: `a61a0c29-ff3f-47e6-abab-dcdf5588ec52`
