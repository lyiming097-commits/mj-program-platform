# 任务卡片悬停与直接编辑发布

用户明确要求部署后，于北京时间2026-11-27 09:39完成前端切换，09:41完成公网验收和收尾。

版本：`mj_program/task-management-frontend:task-hover-20261127-v1`。

镜像ID：`sha256:bd6191c2a0fcdd441d32ad0d0c4fbae81fd379a39fc6cd344095f07f12c846fa`。

## 发布范围

- 任务本体及引用无需预先选中即可直接点击负责人编辑，列表不再隐式改变选择；提交和取消按任务及节点位置共同匹配。
- 桌面任务卡片操作抽屉在真正离开后延迟200ms收起；移回正文或操作区取消收起。
- 修复从操作区返回正文被误判离开、导致抽屉关闭后不再展开的问题，正文和操作区按同一悬停范围处理。

沿用正式版本 `task-card-20261126-v1` 的冻结源码，仅更新 `MindMapNode.vue`、`TaskWorkspace.vue`、`TaskCardDrawer.vue`，并携带相应测试。共享组件、工作台及其他运行源码保持正式基线。只替换任务系统前端，不迁移数据库，不改API或跨日worker，不写生产业务测试数据。

## 候选验证

- 按统一发布入口显式指定 `server.env.docker` 完成配置预检和隔离源码构建。
- 冻结前端单测627项、浮层边界12项通过。边界测试初始两次在首次页面加载时超过原5秒限制；仅将导航加载限制设为30秒，交互等待仍5秒，全部行为断言保留，随后通过。保留失败日志及修改前的源码归档，运行源码哈希保持。
- 候选编译页面11项卡片检查及1项公司／部门列表流程通过，包含快速移动、原生日历、直接编辑、权限和版本冲突，业务API全部模拟或拦截。
- 候选55个静态资源及入口哈希匹配，旧入口资源仍能读取且内容保持。

## 正式验证

- 平台发布锁被另一项正常发布持有期间等待，未解除或绕过锁。取得锁后仅重建 `mj_task_management_frontend`。
- 公网正式编译页面11项卡片检查及1项完整公司／部门列表检查全部通过，包含新增15次连续从操作区返回正文的回归；所有业务API均模拟或拦截，没有生产业务写入。
- 正式55个资源和入口哈希与候选一致，旧入口JS内容保持，匿名受保护API返回401。
- 前端、API、worker、数据库全部healthy且重启次数0；API就绪返回数据库ok。切换时111个非目标容器ID与启动时间保持。
- `:server` 标签已指向新版，临时候选容器已停止并移除。旧镜像、冻结源码及备份保持，可按下述边界回退。

上线证据：`evidence/cutover.json`、`production-verified.json`、`production-assets.json`、`public-api-health.json`、`release-complete.json`。后续修改仍先预览，用户明确要求后再发布。

## 备份与回退

发布目录：`backups/apps/task-management/task-hover-release-20261127-WkeChC/`。已核验 `/dev/sda` XFS，UUID `b6a8a116-d267-4755-b300-758729d7750b`，保存旧镜像、旧静态页面、数据库只读dump、冻结源码及SHA256清单。

回退仅恢复前端镜像 `mj_program/task-management-frontend:task-card-20261126-v1`。持有平台发布锁，使用本目录 `compose.base.yaml`、`compose.apps.yaml`、`previous.override.yaml`，明确指定 `--env-file server.env.docker`，只对 `task-management-frontend` 执行 `up -d --no-deps --no-build --wait`。本次未改数据库，不恢复数据库dump。

证据位于发布目录的 `evidence/` 和 `card-browser/`；发布工具为该目录 `release.py`，仅针对已核对的冻结范围运行。
