# 费用归属与 CRM 项目（2026-11-13，前后端已正式发布）

2026-11-13 11:39（北京时间）已随前端正式版本上线，工作台入口为 `/maijie-expense/release-20261113-expense-review/`。统一预览继续保留。最终构建回归、备份及上线验证见 [正式发布记录](expense-review-frontend-release-20261113.md)。

11:22（北京时间）配套后端及 0018 迁移已随已阅功能发布。先保存现有编辑内容再刷新预览，可获取 `expenseAttributionVersion: 1` 并保存归属。发布及验证见 [配套后端发布记录](item-reviews-backend-release-20261113.md)。

桌面费用明细在“购买方名称”之后、“费用说明”之前增加“费用归属”：部门费用、售后费用、项目费用。选择项目费用时显示可搜索的“项目名称”，可按 CRM 项目名称或编号查询、分页、键盘选择、清空。切换归属时清空原项目关联。申请列表和审批／单据详情的费用说明下显示归属及项目名称。

历史记录归属为空，不自动分类；费用归属本身不新增必填限制。项目费用提交审批时必须选定项目，草稿可以暂存未选项目的状态。手机端保持原界面，编辑已有单据时保留桌面保存的归属与项目关联。

## 数据和权限

- `ExpenseItem` 新增 `expense_attribution`、`crm_project_id`、`crm_project_name`，JSON 字段分别为 `expenseAttribution`、`projectId`、`projectName`。枚举为 `department`、`after_sales`、`project`，空值兼容历史数据。
- Django 生成迁移 `0018_expense_attribution.py`，现已应用到正式数据库。
- 搜索采用 CRM 已公开的 `GET /api/crm/opportunities?view=list-lite&q=...&page=...&pageSize=50`，只展示项目名和编号；沿用当前账号及代理身份的 CRM 可见范围。
- 保存新项目关联和提交审批时，后端通过公开 `GET /api/crm/opportunities/<id>` 核验当前身份权限及项目未删除状态，项目名称采用 CRM 权威值，不信任客户端传入名称。同一次保存相同项目只查询一次。
- CRM 客户端默认地址 `http://crm-backend:8000/api/crm`，可用 `CRM_API_BASE_URL` 配置。沿用已有 `mj_services` 网络。只转发调用方的 Auth 会话 Cookie 和 Authorization，不传用户 ID，不使用内部身份提升权限，不连接 CRM 数据库或导入其他 App 内部模块。
- 已有草稿的相同项目保留已存名称快照；项目更换或提交时重新核验。CRM 无权限、不存在、已删除、不可用或响应异常时阻止新增关联，不产生部分保存。
- 旧编辑器不发送新增字段时，按费用 stableId／数据库 ID 保留已存归属，与明细顺序和 OCR 元数据是否发送无关。部门费用及售后费用由后端清除任何夹带项目值。
- 后端会话新增 `expenseAttributionVersion: 1`。前端对未具备此能力的后端明确阻止保存新归属，保留当前编辑内容，避免旧后端忽略字段后显示保存成功。

## 预览及发布边界

统一预览：<https://oa.hzmaijie.com:4433/__preview/start?app=maijie-expense>，点击“进入预览”。原登录、权限、审计与生产 API 保持不变。

预览服务健康，端口 22005 已返回新增字段组件。可以查看字段、搜索本人有权访问的真实 CRM 项目并保存归属。配套后端及迁移已于 11:22 发布；旧会话仍可能提示“目前仅供预览”，保存现有内容后刷新即可更新能力。正式前端现已发布。

后端发布已完成新盘备份、迁移演练、健康检查及上线验证。正式前端已更新版本入口；日期识别、税额概览等修改一并上线。

## 验证

- 全量 Django 回归：228 项，225 项通过，3 项既有 PostgreSQL 并发测试因隔离 SQLite 跳过。测试运行在无网络、内存数据库容器，无生产数据库及附件挂载。
- 新增 11 项后端测试涵盖归属枚举、项目必填、权威名称、防篡改、历史兼容、重排、保存／提交、关联清空、无权限／离线回滚、认证转发与代理身份。
- `makemigrations --check --dry-run`：No changes detected。
- 前端表单、下拉、上传回归：13 项通过。初次沙箱执行受 Vite 本地端口权限限制，已在允许的环境中重跑成功。
- 浏览器：1440、1024、390 及旧后端能力四个场景通过。覆盖三种选项、条件项目栏、403 与重试、空搜索、过期响应、分页、键盘、清空、切换、保存后刷新重开、项目必填提示、审批展示、手机隐藏新控件并保留已有关联、旧后端禁止假保存。全部会话和业务 API 使用隔离模拟数据。
- Vite 构建通过，保留既有大包提示；App 范围 `git diff --check` 通过。人工核对 1440／1024 表单截图。
- 日志：根目录 `.runtime/expense-attribution-unit-20261113.log`、`.runtime/expense-attribution-build-20261113.log`、`.runtime/expense-attribution-20261113/browser.log`。表单与详情截图保存在 `.runtime/expense-attribution-20261113/`。

真实 CRM 搜索沿用现有公开接口，尚未用用户身份进行实际业务保存。项目权限与项目名称以 CRM 当前返回为准。
