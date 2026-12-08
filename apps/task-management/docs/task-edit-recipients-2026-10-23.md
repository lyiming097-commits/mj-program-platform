# 已有任务保存与旧接收对象解耦（2026-10-23）

## 问题与根因

已有任务详情无接收对象控件，却与创建共用发起部门、接收类型及至少一个接收对象校验。空接收对象的正常任务点击保存会在前端被拦截，未发送 PATCH。打开部门来源的旧任务时还会自动剔除部门收件人；改负责人、卡片分配、标题 `@` 和转交会把旧接收对象重新提交，旧人员或部门失效时连带触发接口校验错误。

后端原本支持字段级 PATCH：仅显式提交 `recipients`／`targets` 时才校验并替换该字段。因此本轮无需修改后端业务逻辑、数据库或历史任务。

## 修改范围

- `TaskWorkspace.vue`：创建专属校验仅在创建执行；编辑保留旧收件信息，不自动修复或纳入详情脏检查，不在 PATCH、队列编辑或负责人操作中重发隐藏收件字段。
- 负责人处理函数默认仅生成负责人字段；新建表单与快捷新建明确保留原有收件默认行为。
- 无操作保存不发内容 PATCH；附件独立保存；失败保留草稿与重试流程。
- 权限、版本冲突、组织版本和新选人员有效性检查不变；不新增授权，不重写来源。
- 无布局、样式和操作习惯变化，不涉及任务系统 2.0 或共享平台代码。

## 验证

全部交互验证使用隔离浏览器及 mock API，不操作真实任务。

- `test_task_edit_recipients.py`：4 项通过，使用当前线上后端镜像、隔离 SQLite、禁用网络。覆盖空收件人各类字段编辑、旧部门／离职人员快照保留、无权限／过期版本仍拒绝、显式非法收件写入仍拒绝。这不是生产 PostgreSQL 迁移验收；本轮无迁移。
- `task-edit-recipients.browser.test.mjs`：1 项多场景通过，覆盖公司、部门、缺旧发起部门和个人日期任务；无操作保存、标题日期、负责人修改／清空、详情失败重试、附件、转交、卡片分配均不提交隐藏收件字段，原记录不变。
- `directory-search.browser.test.mjs`：3 项通过，包括标题 `@` 分配保留原收件信息但不重新提交。
- `task-save-responsiveness.browser.test.mjs`、`task-people.browser.test.mjs`、`task-assignee-defaults.browser.test.mjs`、`taskSaveQueue.test.js`：13 项通过，覆盖局部保存、关联位置同步、参与人、只读权限、队列和快捷新建默认值。
- 隔离源码前端构建通过；保留原有大 chunk 提示，本轮不扩大到拆包优化。
- `git diff --check -- apps/task-management` 通过。未运行全平台／全系统回归。

## 发布范围

发布目录：`.local/deployments/task-editor-recipients-20261023-RurNP2/`。

以当前线上前端对应源码和共享组件为基线，只覆盖本轮 `TaskWorkspace.vue`，不将其他窗口的脏改动打包上线。发布脚本校验线上镜像基线与本轮源码，保存旧前端回滚镜像，并只更新 `task-management-frontend`；后端、跨日 worker 和数据库不重启，迁移只检查不执行。

2026-10-23 09:27 UTC 已发布，前端镜像 `mj_program/task-management-frontend:editor-recipients-20261023-rurnp2`，ID `sha256:afdf8fb1a8599ae089057964f6b2b70c2a71e0c461bb33e51a9d593e6a1665b4`。回滚镜像 `mj_program/task-management-frontend:rollback-editor-recipients-20261023-rurnp2`。

候选容器和正式 HTTPS 原入口分别运行收件人专项浏览器回归，均通过，API 全 mock，没有写真实任务。正式入口返回新资源 `index-gNnUmiqi.js`，内容 SHA-256 与构建产物一致；HTML 保持 `no-store`。截图分别位于 `/tmp/task-edit-recipients-lOe6lk/` 和 `/tmp/task-edit-recipients-oEIhS4/`。

前端健康；本机与正式域名 ready 均返回 `database: ok`。后端、worker、数据库的容器 ID、镜像和启动时间发布前后完全一致，记录在发布目录的 `unchanged.before.txt`、`unchanged.after.txt` 和 `deployed.txt`。初次发布命令因主机 Compose 2.5 不支持 `--wait-timeout` 而退出，未重建容器，镜像别名已恢复；核对原运行版本后改用现有 `--wait` 加外层超时，重新发布成功。
