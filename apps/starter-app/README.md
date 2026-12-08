# 新应用模板

入口 HTML 和 SPA 路由回退统一返回 `Cache-Control: no-store, no-cache, must-revalidate`，包含 304 响应；内容指纹 JS/CSS 保持 30 天 immutable 缓存。脚手架生成的 Nginx 配置同步此规则，见[入口缓存策略](../../docs/operations/frontend-html-cache-policy.md)。

App ID: `starter-app`.

门户入口通过 `portal.visible=false` 隐藏，避免普通用户从应用列表打开模板；后台管理“开发工具 → 应用模板”入口在平台顶部页签打开本应用，Auth 不再保存页面副本。模板源码和脚手架蓝本保留，新生成的业务应用仍默认显示自己的门户入口。

## Start Here

- 开发入口：[全平台规范 skill](../../skills/mj-platform-standards/SKILL.md)。本应用是新应用脚手架的真实源码蓝本，`platform_runtime/scaffold.py` 会复制整个 `frontend/src/`。
- `frontend/src/platform-tokens.css` 维护色板、字号、尺寸、层级与动画；权限页、表格筛选、字段、详情抽屉和离开保护均保留在可运行示例中。
- 浏览器回归：仓库根目录运行 `node --test apps/starter-app/frontend/tests/standards.browser.test.mjs`；需要 `@playwright/test` 和 Chromium，可用 `PLAYWRIGHT_TEST_MODULE` 指定共享测试模块的绝对路径，默认也支持仓库 `.codex-artifacts` 中的现有测试工具。
- 示例页签统一为“示例表格”“示例字段”；“设置”下的页签为“权限设置”。后台入口与脚手架都使用本应用这一份源码。
- 操作反馈示例复用 `@platform-ui` 的 `PlatformActionToast`：顶部浮动、3 秒自动关闭、可手动关闭，相同文字通过 `sequence` 重置计时和进度；确认弹窗和未保存保护独立保留。共享组件自带样式，不依赖宿主的 Tailwind 扫描范围。
- Edit `frontend/src/App.vue` for page content and interactions.
- Edit `frontend/src/styles.css` for layout and responsive rules; reuse `platform-tokens.css` for the platform palette and control dimensions.
- Keep routine work inside `apps/starter-app/`; leave `api.js`, `session.js` and `config.js` unchanged unless the App's API or login integration really changes.

## 详情多选的附加范围选项

模板 `ExampleDetailEditPicker` 透传共享 `PlatformDetailEditPicker` 的参数和事件。多选传入 `option-toggle-label` 时，菜单使用双列选择行：选项的 `label` 显示名称、`description` 显示灰色说明，`toggleChecked` 表示右侧附加勾选状态；`option-toggle` 事件提供 `{ value, checked }`，由业务方同步范围。选中标签显示名称，可悬停查看完整说明；传入 `option-toggle-badge-label` 后，右侧附加勾选开启时，在已选标签内显示同权限管理样式的黄色范围标识。选项可提供 `selectedLabel` 单独控制选中后的单选回显和多选标签，候选菜单及搜索继续使用 `label`；例如候选显示姓名和部门、选中后仅显示姓名。默认单选、多选保持既有行为。

此模式使用原生复选框与 grid 菜单，支持连续勾选、方向键切换行和左右勾选、空格/Enter 勾选及 Esc 关闭归焦；业务方自行决定附加范围是否自动选中该行，不在通用组件中固化组织语义。已发布名单等业务禁用状态仍通过 `disabled` 控制。

## 搜索选择器的候选行与固定底栏

`PlatformSearchSelect` 和 `PlatformTableFilterMenu` 支持可选 `option` 插槽（参数 `{ option }`）与 `footer` 插槽（参数 `{ close, query }`）。候选插槽只负责展示，行点击、选中图标与键盘选择仍由共享组件处理；固定底栏独立于候选滚动区，加载、空结果和失败时均可显示业务操作。Tab 从输入框进入底栏，Shift+Tab 返回输入框，Esc 关闭菜单。底栏打开新增表单时先 `await close({ restoreFocus: true })`，由业务表单处理真实权限、未保存保护和创建结果；关闭子表单后可再次调用此方法归还焦点，避免重新展开菜单。不提供插槽时保持默认布局与行为。

## 本软件优化建议（桌面端）

左侧「设置」之后的「本软件优化建议」入口为 `/starter-app/suggestions/`。
页面使用共享 `PlatformSoftwareSuggestions`，支持真实保存、按软件递增编号、
两行表头筛选、状态列、分页、富文本讨论、图片粘贴与预览、视频附件（MP4/MOV/WebM，20MB）、
关注/未读标记、转为提议任务及执行状态回显。建议不设置分类、手动阶段或暂缓操作。列表不显示编号和操作列；状态由关联任务自动回显，未转任务时显示「待讨论」。
点击标题打开详情，底部依次为「删除、编辑、转为任务」，右上角可关注或取消关注。编号保留在详情中。
桌面详情和讨论中的图片与「我要提议」一致，显示为小缩略图，点击或用 Enter/空格查看大图；原图保留。
讨论记录沿用「我要提议」的记录排版：左侧记录类型、右侧人员与时间、下方富文本正文及分行边界；不设置阶段列。「发表意见」位于讨论记录右上角，点击打开富文本弹窗，支持图片粘贴和预览；关闭弹窗保留草稿，提交成功后自动关闭并更新记录，失败时在弹窗内提示并保留内容。离开建议仍经过未保存确认。
执行区标题为「执行进度」，右上角提供「刷新进度」，任务状态左侧的「操作」字段提供「查看任务」。查看任务复用提议详情抽屉，关闭后返回原建议，保留讨论草稿；任务处理后自动回显进度并更新顶部待办。建议详情不展示执行结果，结果在任务详情内查看。
执行区沿用示例详情字段样式：图标标签、加粗字段值、浅色分隔线和状态标签。
查看任务在初始内容准备好后显示；慢速加载提供稳定提示，避免加载抽屉与任务抽屉反复入场造成闪烁，等待期间可关闭返回建议。
删除需要确认，采用软删除；列表和顶部未读提醒不再显示，原内容、讨论、附件及关联任务保留。

提出人和参与讨论的人自动关注建议；其他人的修改、讨论、附件变更及关联任务更新产生未读提醒。
打开详情仅清除实际已显示版本的未读内容，可在详情右上角取消关注。
桌面门户顶部显示当前应用的建议数量，悬停或点击打开浮窗，新增动态会短暂浮窗提醒。
提醒每 60 秒、窗口重新聚焦及建议操作后刷新。
模板通过同源 iframe 消息声明建议入口；脚手架复制并替换应用 ID 后自动继承此接入。
首次使用显示空列表，不预置示例建议。URL 保存筛选及打开的建议，编辑草稿不写入 URL。

数据由 `feedback` 服务的独立建议模型保存；转任务复用现有提议的负责人目录、
执行和办结确认流程。建议与任务在同一事务内关联，重复或并发转换返回同一个任务。
转换成功后立即刷新门户顶部待办和已打开的任务列表。待接收任务进入负责人的「等我确认」，
接收后进入他的「进行中」，办结后进入提出人的「等我确认」。转给其他人不会计入自己的待接收数量。
服务端沿用提议服务的使用权限；提出人或提议管理员可删除建议、编辑/转任务，其他有使用权限
的人员可查看与讨论。使用模板前须更新提议后端并应用其新增迁移。

此能力通过模板自动进入新生成的 App，脚手架会替换页面路径和 `app-id`；
现有其他 App 可复用相同共享组件及接口。当前未增加手机端菜单入口。

浏览器回归（隔离上下文和模拟 API，不写真实业务数据）：

```bash
node --test apps/starter-app/frontend/tests/suggestions.browser.test.mjs
node --test apps/starter-app/frontend/tests/suggestion-task-drawer.browser.test.mjs
```

测试截图保存在 `.codex-artifacts/software-suggestions/`，其中记录明确标记为浏览器测试。

## Validate

Run from the repository root:

```bash
python3 scripts/appctl.py secrets ensure --app starter-app
python3 scripts/appctl.py check
```

## Backend

Create one isolated Python environment for this App from the repository root.

Linux and macOS (the host-side Python commands are the same):

```bash
python3 -m venv .local/venvs/starter-app
.local/venvs/starter-app/bin/python -m pip install -r apps/starter-app/backend/requirements.txt
.local/venvs/starter-app/bin/python apps/starter-app/backend/manage.py makemigrations
.local/venvs/starter-app/bin/python apps/starter-app/backend/manage.py makemigrations --check --dry-run
.local/venvs/starter-app/bin/python apps/starter-app/backend/manage.py check
.local/venvs/starter-app/bin/python apps/starter-app/backend/manage.py test
```

Windows PowerShell:

```powershell
py -3 -m venv .local/venvs/starter-app
./.local/venvs/starter-app/Scripts/python.exe -m pip install -r apps/starter-app/backend/requirements.txt
$AppPython = (Resolve-Path ./.local/venvs/starter-app/Scripts/python.exe).Path
& $AppPython apps/starter-app/backend/manage.py makemigrations
& $AppPython apps/starter-app/backend/manage.py makemigrations --check --dry-run
& $AppPython apps/starter-app/backend/manage.py check
& $AppPython apps/starter-app/backend/manage.py test
```

Commit generated migration files together with every model change. Host-side checks use an in-memory SQLite database and must not be treated as a production migration test. `app-deploy` runs migrations against the App's Docker PostgreSQL database; the handoff packager rejects any file-based local database left in the App source.

## Frontend

```bash
npm --prefix apps/starter-app/frontend ci
npm --prefix apps/starter-app/frontend run build
```

## Package For Handoff

Run from the repository root after validation:

```bash
git fetch origin
python3 scripts/package_app.py starter-app --base TASK_BASE_TAG_OR_COMMIT
```

Windows PowerShell:

```powershell
git fetch origin
py -3 scripts/package_app.py starter-app --base TASK_BASE_TAG_OR_COMMIT
```

Replace `TASK_BASE_TAG_OR_COMMIT` with the exact tag or commit assigned by the platform owner. Packaging fails if the task contains changes outside `apps/starter-app/`. Send `export/starter-app.app.zip`, its printed SHA-256, the assigned platform baseline, and the test results. Do not manually archive local Secret, database, upload, cache or build directories.

## Deploy

Local developers must explicitly deploy with `local.env.docker`.

Linux:

```bash
scripts/app-deploy.sh starter-app local.env.docker
```

Windows PowerShell:

```powershell
.\scripts\app-deploy.ps1 -AppId starter-app -EnvFileName local.env.docker
```

macOS with PowerShell 7:

```bash
pwsh -File ./scripts/app-deploy.ps1 -AppId starter-app -EnvFileName local.env.docker
```

The Linux shell script depends on Linux Bash, `flock` and `timeout`; do not use it on macOS.

Platform maintainers deploy the accepted package on the target machine with `server.env.docker`. Developers must never receive or use the server environment file, production Secrets or production data.
