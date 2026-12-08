# 招采情报

App ID: `procurement-intelligence`.

## Start Here

- `frontend/src/App.vue` owns the platform shell, navigation and page switching.
- `frontend/src/components/ProcurementIntelligencePage.vue` contains the announcement table, filters, pagination and detail drawer.
- `frontend/src/components/AdminPermissionSettings.vue` contains the Auth organization based administrator assignment page.
- `backend/procurement_intelligence_api/models.py` owns the independent procurement announcement table.
- `backend/procurement_intelligence_api/lecai.py` and the `sync_lecai_procurement` command read the configured Lecai subscriptions.
- Edit `frontend/src/styles.css` for App-specific layout, colors and responsive styles.
- Keep routine work inside `apps/procurement-intelligence/`; leave `api.js`, `session.js` and `config.js` unchanged unless the App's API or login integration really changes.

## Data Ownership

- This App stores procurement announcements in its own PostgreSQL database.
- It does not import CRM code or connect to the CRM database.
- Lecai credentials are mounted from this App's private `lecai-credentials.secret`; credentials are not stored in source or logs.
- Lecai monetary fields arrive in cents and are normalized to yuan before storage.

Run one incremental synchronization inside the backend container:

```bash
python manage.py sync_lecai_procurement --max-pages 1 --sleep 0.5 --timeout 30
```

The list wrapper is `scripts/sync_lecai_procurement.sh`. Production runs it daily at 00:30 Beijing time and synchronizes announcements released on the previous Beijing calendar day. `scripts/backfill_procurement_content.sh` runs at 01:00 and 02:00 Beijing time. It fetches empty bodies in batches of up to 300 announcements and waits a random 1 to 5 seconds between announcements. Each batch uses a temporary container from the running backend image with a 4 GiB memory limit. The wrapper holds the existing account lock across batches and ends when no eligible announcement remains or the Beijing date changes. The 02:00 run skips if the 01:00 run still holds the lock.

Each result and its attempt date are saved together. A restarted run on the same day resumes with unattempted announcements. Announcements whose bodies are still empty become eligible again on a later day. Selection prioritizes the oldest attempt date and then the newest announcement. Adjust the scheduled batch size and container memory limit with `PROCUREMENT_CONTENT_BATCH_SIZE` and `PROCUREMENT_CONTENT_MEMORY_LIMIT` if needed.

## Public API

External systems can retrieve the complete daily snapshot for every source group assigned to an API key:

```bash
curl --get 'https://oa.hzmaijie.com:4433/api/procurement-intelligence/open/v1/announcements' \
  --data-urlencode 'date=2026-08-05' \
  --header 'Authorization: Bearer YOUR_API_KEY'
```

The `date` parameter is required and uses the Beijing calendar date in `YYYY-MM-DD` format. The same date can be requested repeatedly. Responses include complete announcement content and should be upserted by `announcementId`. `X-API-Key` is also accepted when an Authorization header is not practical.

## Validate

Run from the repository root:

```bash
python3 scripts/appctl.py secrets ensure --app procurement-intelligence
python3 scripts/appctl.py check
```

## Backend

Create one isolated Python environment for this App from the repository root.

Linux / macOS:

```bash
python3 -m venv .local/venvs/procurement-intelligence
.local/venvs/procurement-intelligence/bin/python -m pip install -r apps/procurement-intelligence/backend/requirements.txt
.local/venvs/procurement-intelligence/bin/python apps/procurement-intelligence/backend/manage.py makemigrations
.local/venvs/procurement-intelligence/bin/python apps/procurement-intelligence/backend/manage.py makemigrations --check --dry-run
.local/venvs/procurement-intelligence/bin/python apps/procurement-intelligence/backend/manage.py check
.local/venvs/procurement-intelligence/bin/python apps/procurement-intelligence/backend/manage.py test
```

Windows PowerShell:

```powershell
py -3 -m venv .local/venvs/procurement-intelligence
./.local/venvs/procurement-intelligence/Scripts/python.exe -m pip install -r apps/procurement-intelligence/backend/requirements.txt
$AppPython = (Resolve-Path ./.local/venvs/procurement-intelligence/Scripts/python.exe).Path
& $AppPython apps/procurement-intelligence/backend/manage.py makemigrations
& $AppPython apps/procurement-intelligence/backend/manage.py makemigrations --check --dry-run
& $AppPython apps/procurement-intelligence/backend/manage.py check
& $AppPython apps/procurement-intelligence/backend/manage.py test
```

Commit generated migration files together with every model change. Host-side checks use an in-memory SQLite database and must not be treated as a production migration test. `app-deploy` runs migrations against the App's Docker PostgreSQL database; the handoff packager rejects any file-based local database left in the App source.

## Frontend

```bash
npm --prefix apps/procurement-intelligence/frontend ci
npm --prefix apps/procurement-intelligence/frontend run build
```

## Package For Handoff

Run from the repository root after validation:

```bash
python3 scripts/package_app.py procurement-intelligence --base TASK_BASE_TAG_OR_COMMIT
```

Windows PowerShell:

```powershell
py -3 scripts/package_app.py procurement-intelligence --base TASK_BASE_TAG_OR_COMMIT
```

Replace `TASK_BASE_TAG_OR_COMMIT` with the exact tag or commit assigned by the platform owner. Packaging checks committed, staged, unstaged and untracked changes and rejects anything outside `apps/procurement-intelligence/`. Send the generated `export/procurement-intelligence.app.zip`, its printed SHA-256, the assigned platform baseline, and the test results. Do not manually archive local Secret, database, upload, cache or build directories.

## Deploy

Linux developers must explicitly deploy with `local.env.docker`:

```bash
bash scripts/app-deploy.sh procurement-intelligence local.env.docker
```

Windows PowerShell:

```powershell
powershell -ExecutionPolicy Bypass -File ./scripts/app-deploy.ps1 -AppId procurement-intelligence -EnvFileName local.env.docker
```

macOS with PowerShell 7:

```bash
pwsh -NoProfile -File ./scripts/app-deploy.ps1 -AppId procurement-intelligence -EnvFileName local.env.docker
```

The Linux shell script depends on Linux Bash, `flock` and `timeout`; do not use it on macOS.

Platform maintainers deploy the accepted package on the target machine with `server.env.docker`. Developers must never receive or use the server environment file, production Secrets or production data.

<!-- software-suggestions-rollout -->
## 本软件优化建议（桌面）

桌面工作台新增「本软件优化建议」，地址为 `/procurement-intelligence/suggestions/`；共用应用模板的 `PlatformSoftwareSuggestions`。建议按 App ID 隔离，经 `/api/feedback/apps/procurement-intelligence/suggestions` 正式接口读写，保留本应用原有访问与业务权限；建议服务仍独立校验我要提议的使用权限。原型版本管理沿用原建议和附件记录。

支持状态表格、关注/未读提醒、富文本与图片、视频附件、讨论意见弹窗、编辑、软删除、转为任务及真实任务抽屉；建议不提供分类或阶段字段。宿主导航、浏览器返回和门户提醒深链接入草稿/提交保护。手机菜单保持原有入口；桌面专用系统仍按原终端范围使用。
