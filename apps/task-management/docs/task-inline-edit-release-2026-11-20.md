# 任务脑图行内编辑发布

用户明确要求部署后，已于北京时间 2026-11-20 12:40:25 完成 `task-inline-edit-20261120-v1` 正式发布及验收。原入口 `/task-management/` 已生效。

## 发布范围

普通标签可以为空；选中节点直接输入替换原文字，双击／F2 全选编辑。编辑态 Enter／Tab 保存并回到选中态，下一次在选中态按 Enter／Tab 才新增同级／下级。文字撤销、重做使用 textarea 原生历史，退出编辑销毁输入框，下一次编辑不继承旧历史。任务标题、视图及归档分类名称校验、中文输入法保护和保存冲突规则保持。详见 [交互与验证](task-inline-edit-states-2026-11-20.md)。

以上一版正式 `task-local-edit-20261120-v1` 的冻结源码为基线，只叠加 `MindMapCanvas.vue`、`MindMapNode.vue`、`TaskShortcutHelp.vue`、`TaskWorkspace.vue`、`taskApi.js`、`taskTodoTimelineProjection.js` 六个运行文件及对应测试／文档。无后端、数据库迁移、生产任务整理、依赖或共享包修改。

生产构建使用 `scripts/frontend-release.py build --app task-management --env-file server.env.docker --source-root <冻结源码>`，通过配置预检。前端镜像叠加上一版并保留旧哈希资源，HTML 不缓存。仅重建任务前端，API、日期顺延 worker、数据库及其他应用容器保持。

## 验证证据

- 沿用开发阶段的 524 项前端单测、6 项文档浏览器流程和 6 项相关回归结果。
- 候选实际产物的 12 项浏览器验证通过：公司／日期／备忘录的本地及兼容保存、空标签／原生撤销／输入状态、双窗、删除恢复、移动复制保存队列、纯文本脑图。所有业务接口模拟，不向生产写入测试任务。文本脑图首轮因测试包漏带样例文件未启动，补齐后单独补跑通过；其余 11 项沿用原通过证据，未修改产品代码或测试断言。
- 第一次切换健康检查通过，但验证脚本一次并发请求全部资源，出现公网连接超时，自动仅回退前端。原日志保留在 `attempt-one/`。验证脚本改为 4 路并发、连接失败最多 3 次重试，哈希与状态断言保持，再次切换成功。
- 正式入口、51 个静态资源 SHA-256、旧入口 JS 可访问、未登录 API 拒绝访问、服务健康和其他容器未重建检查通过。正式浏览器的 12 项验收全部通过；首轮双窗测试误用了平台首页路径，修正为 `/task-management/` 后补跑通过，原日志保留在 `browser-tests/production-initial/`，其余 11 项沿用原通过证据。没有更改产品代码或放宽测试断言。
- 中文输入法使用自动化组合输入模拟，未进行真实操作系统输入法及钉钉内嵌浏览器人工验收。

## 备份与回退

备份目录：`backups/apps/task-management/task-inline-edit-release-20261120-V8gDg1/`。写入前已核对 `/dev/sda`、XFS 和 UUID `b6a8a116-d267-4755-b300-758729d7750b`。保留冻结源码压缩包、上一版镜像与静态文件、Compose 快照、数据库在线一致性备份和验证日志；数据库备份经 `pg_restore --list` 校验。本轮没有停止写入，也没有改动附件，不将其描述为数据库与附件联合静默备份。

仅前端回退使用本目录 `rollback.override.yaml`，恢复 `task-local-edit-20261120-v1` 前端镜像；后端继续使用原版本，不能恢复旧数据库覆盖上线后的用户修改。第一次资源探测超时时已验证前端回退可用。源码、镜像及数据库备份校验记录分别在 `source-backup.sha256`、`database-backup.sha256`。

最终状态见 `evidence/release-complete.json`；`published-docs/` 保存发布后的文档。候选临时容器已清理，测试日志、截图及回退材料保留在上述新盘备份目录。
