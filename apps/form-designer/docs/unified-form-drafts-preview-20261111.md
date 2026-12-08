# 审批草稿统一管理正式发布（2026-11-11）

用户要求去除“独立表单”，只创建表单、尚未配置和发布流程时保存为草稿。用户验收预览并明确回复“发布吧”后，已正式更新审批前端。没有部署后端或执行数据迁移。

## 行为

- 管理审批表单不再显示“独立表单”分组。原有未关联流程的表单显示在“常用流程 → 草稿”；已有流程的未发布表单仍在所属分组的“草稿”中。
- 新建流程仅完成表单时，点击“保存”保存关联的审批草稿，刷新后可继续编辑。保存不等同于发布，未配置审批人仍允许保存草稿。
- 旧表单草稿保留原 ID、字段和历史表单记录。进入编辑时在本地准备关联流程，可在“表单设计／流程设计”间切换；只保存表单继续保留草稿，点击“保存流程”才持久化流程配置。原发布校验继续生效。
- 切回工作台后再次点同一草稿可继续未保存的编辑。保存关联流程后列表只保留一个草稿条目；回收流程关联的表单不会重新成为未关联草稿。
- 普通发起列表只显示有权使用的已发布流程。总管理员管理旧未关联表单；分组管理员仍按既有范围管理，分类调整不扩大其权限。

## 实现边界

业务代码仅修改 `frontend/src/ApprovalWorkspace.vue` 与 `frontend/src/Designer.vue`。旧表单归类通过已有数据计算，不在列表加载时写数据库。继续调用现有表单保存、流程保存和新审批草稿接口，服务端授权、版本冲突及发布校验均保留。

正式入口：<https://oa.hzmaijie.com:4433/__preview/exit> → 内部管理 → 审批中心 → 管理审批表单。此链接清除预览标记并保留正常平台登录。

## 验证

审批前端构建（含 TypeScript）通过。审批集成回归 33 项、补充分组管理员范围检查 1 项、门户新建／编辑标签回归 7 项均通过。浏览器使用隔离上下文和模拟 API，不使用真实账号创建或发布审批。新增用例覆盖 1440／1024px 旧表单草稿保留、继续配置、刷新与重复显示防护，新建流程只保存表单的草稿持久化，以及分组管理员范围。统一预览服务健康，已确认预览端点加载本轮代码。

截图：`frontend/artifacts/platform-integration/form-only-drafts-1440.png` 和 `form-only-drafts-1024.png`。日志：`.codex-artifacts/approval-unified-drafts-20261111/`。

## 正式发布与验证

发布时间：2026-11-11T10:58:38.313181+08:00。

- 发布目录：`.runtime/approval-unified-drafts-20261111-025304/`，基于前一正式版本 `approval-editor-tabs-20261111-023148/source`，只叠加两个业务文件及审批浏览器测试文件。冻结源码及哈希保存在 `source/` 和 `source-manifest.json`。
- 新审批前端镜像：`sha256:72e35477a5fb89fcded4ab7de013a2364bd986b6516b51c7d41a4f5b4437fb7e`；原镜像：`sha256:8125fb4da67bf634706e0cebba1e7c9a55d5aabfdc54a5cc959614d2166444e4`。新入口资源为 `index-DOvp1qbC.js`、`index-zJUkm5mw.css`，保留旧哈希资源供已打开页面使用。
- 审批数据库备份为 `previous/approval-before.dump`，26,237 字节，SHA256 `c21a79d1ff838ed46971a38a2e9322f59b891b9b01aa3fa27efd4d9db55813e5`，通过 `pg_restore --list` 校验。已保存运行配置和回退镜像。
- 正式构建（TypeScript 与 Vite）通过；构建产物浏览器检查 33 项、门户新建／编辑标签检查 7 项通过。另 1 项依赖开发服务专用组件页面的检查单独通过；该页面不会发布，生产构建与正式网址检查明确跳过它。首次构建测试在此开发页面路径超时的原因与原日志保留在 `built-browser-fixture-only-failure.log`。
- 正式网址浏览器检查 33 项、门户标签检查 7 项通过。使用真实线上静态资源、隔离浏览器和模拟 API，未创建真实审批或修改生产业务数据；未连接真实钉钉客户端。
- 正式首页和审批入口及 JS/CSS 与对应构建产物一致；审批前端、门户、审批 API 和网关健康，未登录请求继续返回 401。`containers-before.json` / `containers-after.json` 确认仅审批前端容器变化。
- 发布使用平台变更锁和单服务 `up --no-build --no-deps`；未改写平台运行配置。结果见 `result.json`、`completion.json`，浏览器日志为 `built-browser.log`、`built-portal-browser.log`、`dev-fixture-browser.log`、`public-browser.log`、`public-portal-browser.log`。

## 回退

确认没有后续审批前端发布后，可执行 `python3 .runtime/approval-unified-drafts-20261111-025304/release.py --rollback`，恢复上一审批前端镜像、重载网关并校验健康。前端回退不恢复数据库，避免覆盖后续业务数据。
