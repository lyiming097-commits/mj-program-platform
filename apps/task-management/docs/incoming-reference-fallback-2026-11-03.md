# 他人交办引用与自动兜底分类

## 确认范围

用户已确认：接收人的主树中，别人创建的任务一律是引用；只有实际创建人可删除任务本体。现有交办任务给所有用户统一整理一次，归入“他人交办我的”。本次没有新增数据库字段或迁移。

## 当前规则

- 主树主动范围仍为本人创建或本人负责的可见任务；参与人、关注人、发起人和部门成员身份不会单独扩大范围。日期、状态、周期主动筛选和携带规则保持原契约，备忘录独立。
- 引用的移动、移除和改父级仅改变自己的主树，不改源公司／部门位置和业务内容。服务端及前端均按实际创建人校正他人任务的引用身份，不信任旧的个人工作本体标记。
- 仍由本人负责、可查看的他人任务没有任何存活位置时，立即回到“他人交办我的”。另有真实引用时不重复补入；去重使用任务 ID，计数读取持久结构，不取当前日期或筛选后的可见数量。
- 已改派、已删除、已失去查看权或来自备忘录的任务不自动恢复。自己的任务继续保留原移除语义。
- 移除最后一个交办引用时，菜单和确认框显示“移回他人交办我的”，说明任务本体保留、只有创建人可以删除。其他引用显示“移除引用”。个人主树整理会同步影响日期及各筛选入口。
- 自动分类使用 `default_role=incoming` 标记，日常改名后仍复用。分类没有下级位置时从活动结构移除；投影中没有可见内容也不显示空壳。普通空标签不清理。底层分类 ID 分配记录及审计保留，不做历史硬删除。
- 全局删除和本体转标签只允许实际创建人；系统／应用管理员及来源树管理者不例外。审核、终止、完成确认配置继续使用来源树管理权限，和删除权限分别计算。

## 全员一次性整理

命令在任务后端环境运行，默认只读：

```sh
python manage.py initialize_personal_incoming
python manage.py initialize_personal_incoming --apply
```

- 仅 `--apply` 写入。使用工作区锁、用户树锁及事务，任何失败整批回滚。
- 查找所有有效任务的当前负责人，排除本人创建及备忘录任务，将所有已有交办任务位置一次性归入兜底标签；只移动最外层交办位置，保留下级任务和标签，避免拆散子树。已有重复引用不作去重删除。
- 原兜底标签在本次初始化中恢复标准名称并置于根下，防止它原本位于任务下方而产生循环。旧错误本体标记修正为引用。
- 不修改任务内容、来源图节点、负责人、日期、状态或权限。仅更新私人结构及对应审计。
- 全局标记为 `AppConfigurationRevision.key=personal-incoming-fallback-20261103`。成功后再次执行只报告 `alreadyApplied`，不覆盖用户随后重新整理的结构；不得为了重跑而删除标记。

## 验证证据

- 前端逻辑测试 342 项通过：`/tmp/task-incoming-unit.log`。
- 后端全量 698 项：695 通过，3 项 PostgreSQL 专用测试在 SQLite 下跳过：`/tmp/task-incoming-backend-final.log`。
- PostgreSQL 上主树、创建／删除权限、内容写入并发和权限并发专项共 36 项全部通过：`/tmp/task-incoming-postgres-tests.log`。
- 浏览器通过主树整理及兜底恢复、删除弹窗、引用标识和位置跳转、主管代看只读。日志分别为 `/tmp/task-incoming-browser.log`、`/tmp/task-incoming-delete-browser-final.log`、`/tmp/task-incoming-reference-browser-final.log`、`/tmp/task-incoming-regression-browser.log` 中的 people 用例。初次回归的旧标题断言及失效测试端口已修正或配置，前两份专项最终日志是通过结果。
- 前端生产构建通过：`/tmp/task-incoming-build.log`，资源 `index-m-66v5Lx.js`、`index-D7Jjx1bY.css`；仅有原有大包提示。引用浏览器回归也使用该构建产物。
- PostgreSQL `makemigrations --check --dry-run` 返回 `No changes detected`；`git diff --check -- apps/task-management` 通过。
- 复核截图：`/tmp/personal-master-WrVHDc/master-tree.png`。浏览器测试使用模拟业务 API，没有生产测试写入。

已从正式库生成独立备份并恢复到隔离 PostgreSQL，实际演练结果：20 位用户、51 个交办任务归属完成整理；第二次执行零变化。1134 条 `TaskItem` 和 1146 条源 `TaskTreeNode` 的完整行哈希前后完全相同。只读预览未写入，重复执行也未产生版本或审计写入。证据和备份位于 `/tmp/task-incoming-rehearsal-PMC1CM/`；演练数据库为独立临时数据库，不是正式库。

验证完成后已清理演练数据库容器及专用隔离网络，停止临时构建预览进程；备份、脚本、日志和截图保留，可重新恢复演练。正式服务未重启。

## 预览与发布状态

首次交付时，代码、构建、回归和全员整理演练完成，尚未正式部署或整理生产数据。遵守根 `AGENTS.md` 的“用户确认完毕后再一次性正式部署”；随后用户明确回复“部署”，已按下方记录完成正式发布及全员整理。

统一前端预览：`https://oa.hzmaijie.com:4433/__preview/start?app=task-management`。沿用平台登录、权限和审计。预览连接正式 API；首次预览阶段的新后端行为仅在隔离测试中验证，不把模拟接口测试视为生产联调。正式发布后后端规则已生效。

发布只更新任务前端、后端和 timeline worker：先做新备份、冻结当前源码输入，沿用线上锁定依赖构建，检查迁移和健康；再在维护窗口运行一次 `initialize_personal_incoming --apply`，复核统计、幂等及任务／源节点未变。保留旧镜像与数据备份，不重启数据库、Auth、Portal、网关或其他应用。

主树初版线上镜像为 `master-tree-20261103-v1`；其正式发布及回滚证据见 [主树初版发布记录](personal-master-tree-2026-11-03.md)。本次发布前，前端已另行上线 `bottom-bar-20261103-v1`，本次完整保留该底栏修复，不用旧主树前端覆盖它。回退应用不得自动回灌数据库，避免覆盖用户后续写入；本次私人摆放的回退需结合初始化审计和后续修改单独评估。

## 正式发布与全员整理（2026-11-03）

用户明确回复“部署”后，于上海时间 19:43:50 开始切换，19:44:45 三个服务健康，19:45 完成原入口资源及浏览器验证。原地址 `https://oa.hzmaijie.com:4433/task-management/workspace/` 不变。

- 前端镜像 `mj_program/task-management-frontend:incoming-fallback-20261103-v1`，ID `sha256:33ec08a029174578df59a8b0b140c44264bbb48aa03b86ddf695354bdfdb7ecb`。
- 后端与 worker 镜像 `mj_program/task-management-backend:incoming-fallback-20261103-v1`，ID `sha256:56c932d9d0cf2404d6698272075405f24ee48459074893179dbd75102786f3a6`。构建前后 `pip freeze` 与旧线上完全一致，不附带升级 Python 业务依赖。
- 正式资源 `index-BNrdFtLC.js`、`index-CBIYcfXr.css`；公网文件与镜像文件逐字节一致。HTML 保持禁止缓存，哈希资源保持长期缓存。
- 备份目录 `backups/apps/task-management/incoming-fallback-20261103-r7znLo/` 包含冻结源码、Compose 快照、构建／测试／部署日志、初始化校验脚本、回滚配置及两次数据库备份。切换时先停止任务后端和 worker，再取得最终备份 `task-management.dump`；SHA-256 为 `035a9aa9259128c9d5d11c2c57e4a8920b9b51845ca00b65dce9a0083766cc82`。备份目录权限为 0700，数据和运行快照不随应用代码交付。
- 用发布镜像及最新正式库备份在隔离 PostgreSQL 上重复演练初始化，36 项主树、权限、并发测试全部通过。无新迁移；隔离库及正式库的 `migrate --check` 通过，正式 Django 系统检查无问题。
- 全员正式整理核对 **21 位用户、78 个任务归属**；其中 20 位用户的结构发生调整，另一位已符合摆放要求。人数与首次演练不同，是期间业务数据增加所致。任务引用及其子树均保留。
- 初始化与全部校验位于同一个外层数据库事务：所有交办位置都位于兜底分类下，旧本体标记改为引用；1174 条任务内容、1181 条源图位置的完整行哈希在整理前后完全一致。任何断言失败会在提交前整体回滚。审计含初始化前后私人结构。
- 正式重复执行验证返回 `alreadyApplied=true`、`changedUsers=0`，没有二次改动。发布后只读命令再次确认幂等标记存在。日志 `production-initialization.log` 保留完整统计及哈希。
- 发布镜像及正式静态资源的四项浏览器回归全部通过，覆盖主树整理／移除最后引用后的兜底恢复、引用身份与定位、主管代看只读、门户嵌入底栏及双屏。日志 `staged-browser.log`、`published-browser.log`。业务 API 使用模拟数据，不用真实用户测试写入。
- 三个任务服务均 `healthy`；公网 live／ready 为 200，数据库正常，未登录 workspace 为 401。启动日志无异常。对比切换前后 101 个非目标容器的 ID 和启动时间，没有变化。
- 回滚镜像 `before-incoming-20261103-r7znLo` 分别保留原后端 `master-tree-20261103-v1` 和原前端 `bottom-bar-20261103-v1`；`rollback.override.yaml` 仅切三个任务服务，不自动恢复数据库。
- 最终切换备份另行完整恢复到隔离 PostgreSQL 的 `final_backup_check` 库，恢复及迁移检查均通过。验收结束后移除本次临时前端、隔离数据库容器和专用网络；正式备份、构建快照、测试证据及回滚镜像继续保留，可重新恢复演练。
