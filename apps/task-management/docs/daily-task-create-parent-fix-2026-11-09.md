# 日期内新增任务保存失败修复

日期：2026-11-09。状态：经用户明确“部署”后，已正式发布 `daily-create-fix-20261109-v1`，仅更新任务 API 后端。前端和跨日 worker 仍使用 `audit-fixes-20261108-v1`。没有新增迁移或修改真实业务数据。

## 现象与原因

个人工作日期中，在当天独有的标签或任务形态标签下新增任务，会返回 404 `TODO_CATEGORY_NOT_FOUND`，界面提示“时间图标签不存在或已删除”。根下或恰好同时存在于合集中的节点下可能成功，因此看起来像反复、局部保存失败。

`tasks_collection` 原先在保存事务前调用 `_todo_category_for_user`。该 helper 没有传递日期安排标志，默认读取完整合集（`0001-01-01`），而真正的父节点只存在于所选日期结构。后续事务虽按 `dailyArrangement=true` 正确选中了日期保存路径，却已被前置校验拦住，重试不能解决。

## 修复范围

- 删除创建任务时这次错误的独立预查询。
- 在原有保存事务及结构锁内，读取请求指定的日期／合集结构，先检查版本，再使用该份结构确认父节点存在。
- helper 改名为 `_todo_category_from_state`，必须显式传入已选定的结构，不再允许隐式查询合集。原任务归类接口沿用其已有结构调用它，业务行为不变。
- 权限、历史日期限制、循环检查、版本冲突、任务本体／引用身份及排序规则保留。不存在、其他日期、其他用户及已移除的节点继续拒绝；失败不留下任务或位置。

仅改任务后端逻辑与回归测试，没有前端、模型或迁移变更。没有为通过保存而把日期节点补入合集，也没有重排或重建用户的日期结构。

## 验证

新增 `backend/task_management_api/test_daily_task_creation.py`，直接调用真实 API 视图及结构保存逻辑，9 项测试覆盖：

1. 今天与未来日期独有标签下创建子任务、连续同级插入，保持顺序、本体身份和所选开始日，不改合集与其他日期。
2. 日期中任务形态标签下新增子任务，保留父任务内容与引用身份。
3. 普通日期任务位置下新增子任务。
4. 标签跨日复制后，在新日期的标签下新增，原日期保持原样。
5. 合集新增继续使用合集结构。
6. 今天不能使用合集、另一日期或不存在的标签 ID，拒绝后无任务／节点／日期版本变更。
7. 日期节点不能用于合集，其他用户的节点不能冒用。
8. 旧版本返回 409，取得当前版本后重试成功。
9. 标签身份记录还存在、但已从目标日期移除时，仍拒绝作为父节点。

修复前运行新增测试复现 5 个失败结果（包含日期子场景），均为相同的 404；修复后运行日期创建、每日安排、时间结构、创建权限、任务位置、日期显示、结构操作共 7 个模块：

- SQLite：121 项，120 项通过，1 项 PostgreSQL 专用回归跳过。
- PostgreSQL：121 项全部通过，含数据库专用用例，耗时 27.691 秒。
- Django 系统检查无问题；`makemigrations --check --dry-run` 返回 `No changes detected`。
- `git diff --check -- apps/task-management` 通过。

源码数据库验证使用断网、临时 PostgreSQL 17.4 容器和只读挂载的当前任务后端源码，不连接生产数据库或外部服务；临时数据库及容器已清理。本次未改前端，不重复执行全部浏览器流程。正式候选镜像另做隔离回归，线上仅做只读业务校验，没有创建生产测试任务。

证据备份目录：`backups/apps/task-management/daily-create-fix-20261109-rdVTix/`。包含修改前源码、修复前失败日志 `before-tests.log`、SQLite 结果 `after-tests.log`、PostgreSQL 结果 `postgres-tests.log` 及测试脚本；原始执行目录为 `/tmp/task-daily-create-fix-20261109-mJZ2If/`。

## 发布与待保存内容

用户确认后已完成正式发布。本次只有 API 创建端点及其 helper 需要更新，不涉及数据库迁移或前端资源，未重启 worker。后续仍按根 `AGENTS.md` 的确认后发布约定执行。

用户的失败草稿应保留，现在可在原页面重试，不要求刷新页面或重新创建同名任务。若重试遇到真实版本冲突，应按原流程取得新版本处理，不能直接覆盖其他已保存的结构。

## 正式发布记录

- 完成时间：2026-11-09 01:38:26 UTC（上海时间 09:38:26）。发布目录：`backups/apps/task-management/daily-create-release-20261109-x5XXl7/`。
- 以线上 `audit-fixes-20261108-v1` 的冻结构建输入为基线，仅替换 `task_views.py` 并加入 `test_daily_task_creation.py`；`input-differences.txt` 确认只有这两项变化。没有打包工作树其他改动，依赖、共享代码和运行配置沿用线上版本。
- 新镜像：`mj_program/task-management-backend:daily-create-fix-20261109-v1`，ID `sha256:e9d602119b79ae42f96affa9c528f448f7295e6d702a0ee23d8038ce0954bf69`。
- 冻结镜像在断网临时 PostgreSQL 中通过 121 项回归，耗时 28.230 秒；Django check 和迁移一致性检查通过。临时测试数据库已清理。
- 切换前持有平台发布锁，已生成 `task-management.dump`，通过 `pg_restore --list` 及 SHA-256 校验。源码及构建输入归档为 `source-and-build-inputs.tar.gz`。
- 只重建 `task-management-backend`；数据库、上传挂载、前端、跨日 worker 和所有其他平台容器的身份／启动时间保持不变。正式后端镜像和关键源码哈希与冻结输入一致。
- 线上 live／ready 返回 200，未登录任务创建仍返回 401；前端 HTML 返回 200 且与原版本一致。Django check、`migrate --check` 通过，发布日志无异常标记。
- 在数据库只读事务内，验证原报错的日期父节点 488 可由新 helper 找到并通过父路径校验，日志为 `ORIGINAL_DAILY_PARENT_488_VALIDATED_READ_ONLY`。未发送真实创建请求或写入测试任务。
- 证据：`backend-release-tests.log`、`config-check.log`、`backup.sha256`、`live-parent-check.log`、`public-verification.log`、`task-containers-after.txt`、`deployment-completed.txt`。工作区发布状态文档在上线后补记，不改变冻结镜像。

如需回退，持有平台发布锁后使用同目录 `compose.base.yaml`、`compose.apps.yaml`、`rollback.override.yaml`，仅对 `task-management-backend` 执行 `up -d --no-deps --no-build`，恢复 `audit-fixes-20261108-v1` 并检查健康。没有 schema 降级需求，不用备份覆盖上线后的用户业务写入。
