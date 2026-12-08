# 售前任务催办：前后端发布

2026-11-06 11:29（北京时间）完成催办后端发布；13:17 完成用户确认后的前端生产发布。

## 交互

- 点击「催办」直接提交，不增加确认弹窗。
- 返回结果后，在页面正中央显示深色 tips，文字居中，2 秒后消失。
- 区分排队发送、钉钉已受理和失败结果；提交期间禁用重复点击，失败重试沿用原消息编号。
- 使用 `status` / `alert` 播报结果，保留焦点；切换页面或身份时清理提示。

预览入口：<https://oa.hzmaijie.com:4433/__preview/start?app=after-sales-2>。预览使用生产 API、既有登录及权限。

## 后端范围

新增 `POST /api/after-sales-2/presales/tasks/{id}/reminder`，校验应用权限、项目可见范围、CRM 写入权限、任务版本及负责人，接收人仅从已保存的任务分配读取。完成或取消的任务不能催办。通过共享机器人客户端发送，保留消息 UUID 与业务编号，在项目中记录实际操作者及催办结果。结果缺失、失败或未知时不返回成功。

发布基于当时的生产镜像，仅覆盖机器人客户端导入、催办处理函数和 URL。未发布工作区中其他待发布代码，无数据库迁移，数据库迁移记录摘要保持不变。全部既有容器中仅 `mj_after_sales_2_backend` 被重建。

- 发布镜像：`mj_program/after-sales-2-backend:presales-reminder-20261106-032151`
- 镜像 ID：`sha256:8d5bcb72cf65b756e4e715914176f9f8606819867a75b4cd4e7f488c7297a50a`
- 回滚镜像：`mj_program/after-sales-2-backend:rollback-presales-reminder-20261106-032151`
- 发布、哈希及回滚脚本记录：`.runtime/presales-reminder-release-20261106-032151/`

## 验证与备份

- 在发布候选镜像和隔离 PostgreSQL 中通过全部 41 项任务测试，包括催办权限、接收人、版本冲突、失败结果、UUID 重试及代理审计。
- 浏览器相关 4 项测试通过，验证点击即发送、没有确认框、几何位置及文本居中、2 秒消失、提交防重和失败重试；前端构建通过。
- `appctl.py check` 校验全部 20 个 App 清单及 Secret 文件通过；线上 Django check 通过。
- OA 与服务域名 readiness 均返回 200；匿名催办 POST 返回 401；催办 URL 正常解析，仅支持 POST；机器人能力查询通过。
- 测试使用模拟消息发送，没有向员工发送测试通知；未实测钉钉客户端送达。
- 数据库备份 `backups/apps/after-sales-2/after-sales-2-db-20261106-032653.dump` 已在隔离 PostgreSQL 实际恢复，确认 38 张表、48 条迁移记录。
- 附件备份 `backups/apps/after-sales-2/presales-reminder-20261106-032151-uploads.tar.gz` 已完整读取校验。备份哈希保存在发布记录的 `backups.json`。

提示截图：`.codex-artifacts/presales-tasks/reminder-tip-two-seconds.png`；浏览器及构建日志：`.codex-artifacts/presales-reminder-centered-*-20261106.log`。

## 前端生产发布

用户确认后，于 2026-11-06 13:17（北京时间）发布任务卡片、催办与进行中任务详情。催办点击后直接提交，在页面中央显示 2 秒 tips，文案已移除「，钉钉正在发送」。进行中卡片仅显示「查看」「催办」，详情沿用已上线催办 API。

以前一生产镜像对应的保留源码为基线，仅加入 5 个任务相关文件的差异；父组件只增加打开项目事件转发。经营数据统计等其他预览改动未包含在发布包内。

- 前端镜像：`mj_program/after-sales-2-frontend:presales-task-ui-release-20261106-050933`。
- 镜像 ID：`sha256:f3c84e8a36203aa071a2304354ce74ac6aef2d5e654662013d79d04576fbd7c9`。
- 回滚镜像：`mj_program/after-sales-2-frontend:rollback-presales-task-ui-release-20261106-050933`。
- 静态文件备份：`backups/apps/after-sales-2/presales-task-ui-release-20261106-050933-static-attempt2.tar.gz`，已完整读取校验，哈希见发布目录 `backups.json`。
- 发布目录：`.runtime/presales-task-ui-release-20261106-050933/`，包含隔离源码、批准范围补丁、构建及浏览器日志、上线脚本、前后容器状态和 `verification.json`。
- 实际候选镜像的 25 项浏览器回归全部通过，涵盖催办、详情、任务编辑、工作量、项目查询和手机端；构建与遮罩静态检查通过。
- 线上 19 个实际开放的候选资源和保留的 10 个旧资源哈希全部一致；镜像内全部候选文件均一致，保留原 Nginx 配置及未使用 SVG 的原有回退行为。
- OA 与服务域名 readiness 均为 200；匿名任务、统计、项目查询及催办操作均为 401。仅前端容器发生变化，后端未重启、未运行数据库迁移。

测试接口全部模拟，未向员工发送测试通知。
