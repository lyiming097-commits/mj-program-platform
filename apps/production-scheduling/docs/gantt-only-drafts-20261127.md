# 甘特逐任务加入草案：候选交付

日期：2026-11-27。仅修改生产排程 App；保留工作树中的其他变更。未更新正式服务、未修改正式数据。

## 已实现行为

- 总任务、任务单列表及详情不再提供加入草案、安排日期、整单／批量加入、勾选和预览。表头筛选、排序、分组、显示列、分页、办理、材料保障和 Excel 导出保留；移除勾选列后重新对齐固定列与表头。
- 甘特日历、右侧待排池及当天完整任务列表均通过任务属性逐项操作。未加入时显示“加入草案”，已有条目显示“调整草案”；无草案先创建空方案，再确认当前任务日期。总任务“查看关联甘特”和任务“甘特定位”仅切换查看范围，不创建或修改草案。
- 继续使用原方案保存接口，保留其他任务条目，只替换当前执行任务；重复调整不产生重复条目。保存前检查当前甘特视图、弹窗来源和草案身份，离开后不延续待加入任务；迟到响应不能覆盖新视图。
- 发布方案只读，锁定、已开工及已完成任务沿用原限制。取消不保存，修改后关闭保留未保存确认，409 保留表单输入。空方案创建、方案选择、校验、发布和只读历史继续可用。
- 方案页及后端完全移除复制／恢复历史方案功能。自动排程继续停用；原车间排单即时改期和生产办理未改变。

## 接口与数据兼容

下列 `POST` 路径已从候选路由、视图、专用服务和输入校验中移除，均以 `/api/production-scheduling/workshops/aps/` 为前缀：

| 已移除路径 | 候选结果 |
| --- | --- |
| `master-tasks/include-preview` | 404 |
| `production-sheets/include-preview` | 404 |
| `plans/{id}/include` | 404 |
| `plans/{id}/restore` | 404 |

方案动作仅路由到 `auto / validate / publish`，视图亦拒绝未知动作；移除路径不会进入发布等其他写入分支。自动排程接口仍按当前停用策略拒绝。

`POST plans/{id}` 保持原版本、幂等和完整条目保存契约。甘特单任务编辑提交原条目集合，仅更新当前任务；不把接口改成单元素覆盖，以免丢失其他条目。查询、汇总、执行、发布、导出和兼容字段继续保留。

无数据库迁移，不删除既有草案、方案条目、发布历史或操作审计。`makemigrations --check --dry-run` 确认无模型变化。

## 验证结果

| 范围 | 结果与覆盖 |
| --- | --- |
| 隔离 PostgreSQL 后端 | 194 项通过；包括四接口真实 HTTP 404 且不发布、不改变任务日期，单项保存保留其他条目，幂等、409、权限、校验和发布 |
| 甘特浏览器 | 17 场景通过；日历／待排池／当天列表逐任务加入、重复调整、取消、拖动、首次新建、409、只读、锁定、键盘、快速切换和历史导航 |
| 任务单浏览器 | 7 场景通过；入口及勾选移除、固定列与表头对齐、筛选、分页、详情与甘特定位无写入 |
| 总任务浏览器 | 6 场景通过；列表与详情无加入入口，保留关联甘特、分页和历史 |
| Excel 导出浏览器 | 5 场景通过；整单导出、抽屉保留、失败与重试、两档桌面和原手机入口 |
| App 综合浏览器 | 10 场景通过；八视图、无闪黑、草稿离开保护、工艺设置、白名单、手机六位报工及附件 |
| 材料保障浏览器 | 6 场景通过；独立加载／重试、切换隔离、权限撤销、数量精度和手机原流程 |
| 静态／构建 | Django check、无迁移检查、差异空白检查通过；使用 `server.env.docker` 的隔离源码前端候选构建通过 |

共验证 51 个独立浏览器场景。移除勾选列后的旧偏移断言、已移除批量接口的旧用例已同步更新；失败项修正后定向复验通过。完整首次日志和定向复验日志均保留，最终逐项结果见[机器验证汇总](evidence/gantt-only-drafts-20261127/verification-summary.json)。所有浏览器使用本机已安装 Chromium、环回隔离后端及测试身份，不使用正式用户会话或创建生产测试单。

截图人工核对及几何断言覆盖 1440×900、1024×768、390×844，未发现页面横向溢出；宽表在表格内部滚动。

| 代表截图 | 链接 |
| --- | --- |
| 任务单，无选择／操作列 | [1440](evidence/gantt-only-drafts-20261127/tasks/tasks-1440.png)、[1024](evidence/gantt-only-drafts-20261127/tasks/tasks-1024.png) |
| 总任务详情，仅保留关联甘特 | [1440](evidence/gantt-only-drafts-20261127/master/master-detail-1440.png)、[1024](evidence/gantt-only-drafts-20261127/master/master-detail-1024.png) |
| 甘特属性与周历 | [1440](evidence/gantt-only-drafts-20261127/gantt/calendar-1440-properties.png)、[1024](evidence/gantt-only-drafts-20261127/gantt/calendar-1024-properties.png) |
| 当天任务逐项加入 | [确认表单](evidence/gantt-only-drafts-20261127/gantt/day-task-single-draft-1440.png) |
| 方案，无复制入口 | [方案页](evidence/gantt-only-drafts-20261127/gantt/plans-without-copy-1440.png) |
| 原手机办理 | [390×844](evidence/gantt-only-drafts-20261127/app/mobile-task-390.png) |

## 候选与预览

候选及修改前源码保存在新盘：`backups/production-scheduling-gantt-only-20261127-mn3e83ef/`；写入前核对存储为 `/dev/sda`、XFS、UUID `b6a8a116-d267-4755-b300-758729d7750b`。构建命令：

```bash
python3 scripts/frontend-release.py build --app production-scheduling \
  --env-file server.env.docker \
  --source-root /usr/local/mj_program_platform/backups/production-scheduling-gantt-only-20261127-mn3e83ef/source \
  --out-dir /usr/local/mj_program_platform/backups/production-scheduling-gantt-only-20261127-mn3e83ef/dist
```

最终浏览器回归使用该候选 `dist`，已核对其前端源码与当前实现一致。当前统一预览运行正常：[打开生产排程](https://oa.hzmaijie.com:4433/__preview/start?app=production-scheduling)。预览连接正式 API，保留原登录与白名单；新 UI 可核对，四接口下线已在隔离后端验收，正式后端在后续配套发布前仍保持原接口。无需新增后端路由即可核对本轮 UI。

## 发布、回退与未完成项

本次不正式发布。待用户确认后再配套更新本 App 前后端，按平台规则完成新盘备份、健康检查与上线验证。无迁移或历史数据回填步骤。

若正式上线后需回退，应成套恢复原前后端镜像，不删除期间产生的草案或历史；旧版本会重新提供本轮移除的入口与接口，须明确回退行为后再执行。保留既有数据库版本、审计和任务事实。

实现及约定验证已完成；尚未执行用户另行确认的正式发布及正式登录态上线核验。无新增技术债务或临时业务妥协。既有甘特查询规模、人工产能资料等债务保持原记录，不在本轮扩大优化范围。

## 同日追加：合并任务列表工具栏

按界面反馈，将任务单和总任务的两行工具栏合并为一行，移除“当前生效计划”说明，“任务单／总任务”切换固定在左侧。排序、分组、显示列、清空筛选、刷新及新建方案保留；较窄桌面仅省略来源说明，控件保持可用。更窄的嵌入容器允许自然换行，不挤压按钮。

任务单 7 项、总任务 6 项现有浏览器回归全部通过，覆盖 1440×900、1024×768 及 390×844 原手机入口；截图核对两种桌面宽度均为单行，页面无横向溢出。正式配置隔离构建通过，无后端修改或新增技术债务，尚未正式发布。

- 截图：[任务单 1440](evidence/task-toolbar-20261127/tasks/tasks-1440.png)、[任务单 1024](evidence/task-toolbar-20261127/tasks/tasks-1024.png)、[总任务 1024](evidence/task-toolbar-20261127/master/master-list-1024.png)。
- 候选及日志：`backups/production-scheduling-task-toolbar-20261127-da4z1n6b/`；使用 `server.env.docker`、该目录的 `source` 与 `dist` 按同一正式配置构建命令生成。
- 统一预览直接读取更新后的源码；继续使用正式 API 及原权限，未更新正式服务。

## 同日追加：移除任务列表来源说明与操作区

任务单及总任务两种模式均移除“采购下达任务 · 材料与执行进度通过接口同步”说明、“刷新”和“新建排程方案”按钮，删除列表专用的操作插槽及其样式，不保留空白占位。任务查看方式仍靠左，排序、分组、显示列、表头筛选、分页及详情保持可用。甘特和排程方案页仍使用共用刷新／新建能力，因此保留相关服务、后端接口及业务逻辑；本次没有后端或数据库变化。

使用 `server.env.docker` 完成隔离源码候选构建，候选及修改前文件保存在新盘 `backups/production-scheduling-task-tools-removal-20261127-g35x57qp/`（`source/`、`dist/`、`before/`、`task-delta.patch`、构建和各套件日志）。任务单 7 项、总任务 6 项、甘特 17 项、App 综合 10 项现有浏览器回归全部通过，共 40 项。原刷新按钮用例改从排序、切换查看方式触发查询，继续验证慢请求、失败重试、旧接口和权限撤销；确认从任务列表离开后仍能在方案页新建空草案，且不夹带已取消的甘特任务。

人工核对两种模式的 1440×900、1024×768 截图：工具栏没有被移除内容或空白行，模式切换靠左、其余控件靠右，页面无横向溢出。综合回归覆盖原 390×844 手机办理与附件流程；未扩展或修改手机界面。

- 任务单截图：[1440](evidence/task-tools-removal-20261127/task-list/tasks-1440.png)、[1024](evidence/task-tools-removal-20261127/task-list/tasks-1024.png)。
- 总任务截图：[1440](evidence/task-tools-removal-20261127/master-tasks/master-list-1440.png)、[1024](evidence/task-tools-removal-20261127/master-tasks/master-list-1024.png)。
- [机器验证汇总](evidence/task-tools-removal-20261127/verification-summary.json)。

实现与本次验证完成，无新增技术债务、临时方案或已知新增风险；未完成项仅为用户核对预览后的正式发布。统一预览读取已更新源码，连接正式 API，匿名访问仍返回 401，未改变登录、白名单或审计。浏览器截图来自隔离后端及测试身份，不代表正式用户登录态验收；本次不正式发布。
