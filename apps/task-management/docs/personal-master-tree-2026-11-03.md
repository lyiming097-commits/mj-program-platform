# 个人工作“全部”主树

本文保留主树初版的实现与正式发布证据。其“隐藏引用不复活、空默认标签不清理”的行为已由后续确认需求替代；最新规则与待发布状态见 [交办引用与兜底分类](incoming-reference-fallback-2026-11-03.md)。本页下方的初版发布记录不代表后续修改已发布。

## 当前行为

- 日历下方、“我的任务”上方增加“全部”，显示本人创建或本人负责的任务并集。来源可以是公司、部门、自建视图或个人工作；始终先检查内容查看权限。发起人、参与人、关注人和收件人身份本身不新增成员。
- “全部”不做状态／周期过滤，保留纯标签；右侧数字按任务 ID 去重统计未完成任务，包含按规则携带的任务。选择入口与折叠状态沿用个人工作记忆。
- 新收到而且共享结构中没有任何位置的任务，进入普通标签“他人交办我的”。标签使用 `defaultRole=incoming` 识别，可以改名、移动、新增下级和删除。删掉后只有再次收到新任务时才新建默认收纳标签。
- 本人创建的尚未安排任务加入主树根。已存在的真实共享位置、明确引用及隐藏移除标记都视为已收纳，刷新不会拉回原处、重复生成位置或复活已移除的引用。
- “我的任务”=本人创建且负责人是本人或空；“他人交办我的”=他人创建且本人负责；“我交办他人的”=本人创建且负责人是别人或空。原状态／周期筛选保留。
- 所有入口与日期读取同一私人结构。日期主动规则及长期提醒、交办他人的创建日例外不变；主动命中后携带全部递归下级和单链父路径，不带父路径的其他兄弟。仅作为上下文的任务不能独立产生日期提醒。
- 移动、剪切粘贴只改个人结构，不改变源公司／部门图位置、任务内容、周期或日期。备忘录独立。代看其他人的“全部”仍只读，权限撤销后内容立即不再返回。

## 实现

- `personal_master_tree.py` 在已授权读取后按用户一次性补齐新任务位置；工作区与用户树按现有顺序加锁，重读树版本后保存。已收纳时不写库。没有新增数据库字段或迁移，不批量重排旧结构。
- `todo_timeline.py` 保留默认收纳标签的角色元数据。新增或普通编辑仍使用同一共享树 API 及版本冲突检查。
- 前端复用日历入口、脑图节点、拖动和折叠逻辑；主树只是新的选择模式。定位跳转保留该模式，导航失败恢复来源入口。
- 保留工作区中其他任务系统及其他应用的在途修改，不以当前 Git diff 作为本次单独改动清单。

## 验证与发布状态

- 前端逻辑测试：339 项通过，日志 `/tmp/task-master-all-unit.log`。
- 后端全量：692 项，其中 689 项通过、3 项原有跳过，日志 `/tmp/task-master-backend-final.log`。覆盖新增收纳幂等、改名复用、删除后重建、隐藏不复活、权限撤销、跨用户隔离、携带分支、移动不改源图和过期版本拒绝。
- 浏览器共 10 个场景通过：主树新增／改名／拖动／刷新、原集合与归档操作、三个入口身份筛选、日历切换、五种入口的任务位置跳转与失败恢复、代看只读。日历 19 次切换无重新挂载，位移为 0px。日志 `/tmp/task-master-browser.log`、`/tmp/task-master-groups.log`、`/tmp/task-master-calendar.log`、`/tmp/task-master-navigation.log`、`/tmp/task-master-location-final.log`、`/tmp/task-master-readonly.log`；navigation 日志的旧日历断言失败已在 calendar 独立回归中修正并通过。
- 生产构建通过，保留既有的大包告警。最终资源 `index-Ch5qL7To.js`、`index-CHNC2ST0.css`。迁移检查返回 `No changes detected`，差异格式检查通过。
- 主树截图 `/tmp/personal-master-XIPTw7/master-tree.png`，只读截图 `/tmp/personal-work-people-1X1dNj/personal-work-person.png`；均为隔离测试数据。

浏览器测试全部拦截业务 API，后端使用无网络容器及内存 SQLite，未写入正式任务、权限或数据库；没有以 SQLite 测试替代生产 PostgreSQL 发布检查。

统一预览入口为 `https://oa.hzmaijie.com:4433/__preview/`，选择任务管理。预览只提供当前前端，连接的仍是正式后端；自动收纳的服务端新逻辑在正式发布前不会在生产生效。完整前后端契约通过隔离测试验证，不把模拟接口验证表述为生产联调。

## 正式发布（2026-11-03）

用户明确回复“部署吧”后，于上海时间 17:24 完成正式切换，17:25 完成上线验收。原入口 `https://oa.hzmaijie.com:4433/task-management/workspace/` 不变。

- 前端：`mj_program/task-management-frontend:master-tree-20261103-v1`，镜像 `sha256:30383b1a7c9c4eec05343aeb221a8c012a357cb918d8becb95c8d1ac9ab0a16b`。
- 后端及 timeline worker：`mj_program/task-management-backend:master-tree-20261103-v1`，镜像 `sha256:706ce523d3668c6752bd014fa6739dc917e93a05ce7e414058e14051a24c71bc`。
- 正式打包资源为 `index-DOvDmNCD.js`、`index-DUAGWC3U.css`；公网下载 SHA-256 与镜像内文件一致。HTML 保持禁止缓存，哈希资源保持长期缓存。
- 备份目录：`backups/apps/task-management/master-tree-20261103-JzhR1k/`。数据库 `task-management.dump` 的 SHA-256 为 `7253a470a9b4b4e7a33559de2394ff1ec25d1103a2eae0b93b2b2d6754a77ebe`；已通过 `pg_restore --list`，并完整恢复到隔离 PostgreSQL 17 验证。源码与构建输入快照、原运行配置、镜像和容器元数据同时保留。
- 本次没有新增迁移。隔离恢复库及正式数据库的 `migrate --check` 通过，正式启动显示 `No migrations to apply`；Django 系统检查无问题。
- 后端构建使用线上 `pip freeze` 约束文件，沿用 Django 5.2.16 等已验证依赖；约束文件与构建用 Dockerfile 仅保存在上述备份目录的 `build-context/`，没有修改应用源码 Dockerfile或共享依赖。避免在仅发布业务功能时顺带升级未锁定依赖。
- 发布镜像在隔离 PostgreSQL 上的 11 项主树／行锁回归全部通过，日志 `postgres-master-tests.log`。正式地址资源的 8 项浏览器回归全部通过，覆盖主树新增、改名、移动、刷新记忆、身份筛选、代看只读和五种入口定位；日志 `published-browser-tests.log`。浏览器业务 API 全部模拟，没有使用真实用户创建／修改测试任务。
- 前端、后端、worker 均为 `healthy`；公网 live／ready 返回 200，数据库连接正常，未登录 workspace 返回 401。上线日志无异常。逐一对比原有非目标容器的 ID 与启动时间，确认数据库、Auth、Portal、网关及其他应用均未重建或重启。

回滚镜像保留为 `mj_program/task-management-backend:before-master-20261103-JzhR1k` 和 `mj_program/task-management-frontend:before-master-20261103-JzhR1k`（均对应原 `horizon-fixes-20261103-v1`）。同目录 `release.override.yaml`、`rollback.override.yaml` 记录精确服务镜像；只切换三个任务服务。应用回退不得自动回灌数据库，避免覆盖发布后用户的新写入。隔离验证数据库及网络在验收完成后移除，正式备份继续保留。
