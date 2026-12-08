# 交办筛选与备忘录位置

按用户本轮要求直接部署，仅更新任务前端，无后端或数据库变更。

- 脑图选择“我的任务”后，右侧新增其下方同级的“备忘录”，移除左侧日历备忘录入口。日期、整周和两个交办入口不附带备忘录。
- 备忘录保留原普通树、视图 ID、编辑能力和权限，不受任务筛选影响，也不计入任务集合或日期数量。搜索与节点位置定位直接打开同级备忘录。
- “他人交办我的”保留名称，“交办他人的”统一更名为“我交办他人的”。
- 三个任务集合复用根标题下的两排筛选：状态“全部／未开始／进行中／已归档”，周期“全部／短期／长期”。各集合页面内独立记住选择，刷新默认进行中及全部周期。
- 筛选只决定主动命中，携带全部递归下级和单链父路径，不隐藏被携带节点、不增加祖先兄弟分支。日期／整周完全绕过状态和周期筛选，日期主动规则保持原样。
- 交办根和来源目录仍只读；按来源目录里的每条真实业务分支分别判断归档。完成／终止当天不归档，次日重算。来源目录在不同筛选间共享折叠状态，兼容迁移旧周期与归档组记忆。
- 时间看板使用同一筛选，保留其独立备忘录入口。看板备忘录返回脑图时转入“我的任务”的同级备忘录。

## 验证

- 全部 320 项前端逻辑测试通过，含来源内独立归档、主动／携带、备忘录隔离、折叠记忆迁移。
- 统一源码预览验证交办筛选、只读限制、完成与重启、隐藏项搜索、备忘录新增和刷新恢复、共享树移动与连续新增、跨月折叠恢复。
- 18 次日历切换逐帧检查：DOM 未重建，位置及宽度偏移 0px，日历高度不变。
- 代看只读、时间看板及从日期／我的任务／他人交办我的进入节点位置导航共 11 个浏览器场景通过。导航包括权限撤销后回退到原集合。所有浏览器业务请求使用隔离 mock，没有修改真实任务。
- 前端构建通过，保留原有大资源包提示。
- 预览截图：`/tmp/task-memo-jeLbej/memo.png`、`/tmp/calendar-outgoing-U3jypy/outgoing.png`、`/tmp/calendar-incoming-ey9VWP/incoming.png`。

## 发布

- 2026-11-02 19:22（Asia/Shanghai）仅替换 `task-management-frontend`；后端、日期 worker、数据库的容器 ID 和启动时间均保持不变，全部健康。
- 镜像：`mj_program/task-management-frontend:collections-memo-20261102-v1`，ID `sha256:41cc5244c49520c26ba023d8c2d557d518a6ff017ef13198416153fec6bf40eb`。
- 回退版本：`mj_program/task-management-frontend:my-task-filter-node-20261102-v1`，镜像保留。
- 数据库备份：`/usr/local/mj_program_platform/backups/apps/task-management/collections-memo-20261102-qfqEvl/database.dump`，已通过 `pg_restore --list` 归档校验；无迁移或数据修改。
- 内外网原 `/task-management/workspace/` 入口、`health/live` 和 `health/ready` 均返回 200；HTML 保持 `no-store`。资源 `index-CVxXCDIl.js`、`index-pgK0Guq3.css` 在内网、外网与容器内的 SHA-256 完全一致。
- 上线后通过网关复测交办筛选、我的任务筛选和备忘录主流程，3 项全部通过。上线截图：`/tmp/calendar-outgoing-twz5EX/outgoing.png`、`/tmp/task-memo-c27ILt/memo.png`。
