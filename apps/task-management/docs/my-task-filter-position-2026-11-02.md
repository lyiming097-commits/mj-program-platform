# 我的任务筛选位置

用户要求将两排筛选挂到脑图中间“我的任务”节点标题下面，并明确授权验证后直接正式部署。

- 脑图左侧日历只保留“我的任务”入口和未完成数量。状态／周期按钮移入内容根标题下，继续显示原数量和选择状态。
- 复用 `TaskPersonalTaskFilters`，保留时间看板左侧的原位置。脑图根节点尺寸参与树布局；日历不再因显示筛选而增高，切换入口保持位置和尺寸稳定。
- 筛选按钮隔离指针、双击、右键及键盘事件，避免误选、误拖或新增节点；根标题仍支持选中、右键新增和作为移动目标。
- 仅改变控件位置；状态、周期、主动／携带显示、日期及整周独立规则、权限与保存保护保持原样。无后端变更或数据库迁移。

## 验证与发布

- 64 项筛选、布局、日期投影和长期提醒单元测试通过。统一前端预览中的筛选主流程、共享树移动、交办入口、日历切换稳定性共 4 个浏览器场景通过；日历连续 18 次切换未重建，位置和尺寸偏移为 0px。
- 已检查 1180/1440 桌面截图，筛选位于内容根标题下，最大 `999+` 数量不溢出。键盘选择筛选不会触发脑图新增；保存失败继续保留草稿和原筛选。
- 预览首次稳定性测试遇到测试浏览器未模拟预览 HMR 的连接错误；补齐与主流程相同的 HMR 隔离后通过。未改动正式 HMR、登录或权限。
- 正式前端构建通过，保留现有大资源包提示。2026-11-02 18:58（Asia/Shanghai）仅替换任务前端服务；后端、worker、数据库的容器 ID 和启动时间保持不变。
- 镜像：`mj_program/task-management-frontend:my-task-filter-node-20261102-v1`，ID `sha256:5a3e1e956c8a830e85570c236baab5b0f21cd7579859b003e4f479ae7e1d4ffc`；回退镜像 `mj_program/task-management-frontend:my-task-filters-20261102-v1` 保留。
- 发布前备份：`/usr/local/mj_program_platform/backups/apps/task-management/my-task-filter-node-20261102-h0b73I/database.dump`，已通过 `pg_restore --list` 归档目录校验；无数据库恢复或迁移。
- 内外网原入口及 `health/live`、`health/ready` 返回 200；HTML 保持 `no-store`，资源 `index-BRjqWR78.js`、`index-DBPUHKS8.css` 内容哈希与新镜像一致。前端容器健康，上线后的筛选主流程浏览器回归通过。
- 浏览器业务 API 均使用隔离 mock，未操作生产任务。预览截图：`/tmp/task-long-entry-Pg0ubF/restored-mindmap-1440.png`、`/tmp/task-long-entry-Pg0ubF/restored-mindmap-1180.png`；上线回归截图：`/tmp/task-long-entry-v9Pdjf/horizon-groups.png`。
