# 售前项目管理七项调整（2026-11-17）

> 后续状态：本轮前后端已于2026-11-17正式发布；下文保留开发预览时的记录。见[正式发布记录](presales-feedback-release-2026-11-17.md)。

本轮交付[统一前端预览](https://oa.hzmaijie.com:4433/__preview/start?app=after-sales-2)，没有正式部署。进入“售前服务 → 项目管理”查看。改动仅作用于桌面售前页面，原手机入口保持现状。

## 完成内容

| 调整 | 页面行为 |
| --- | --- |
| 缩小流程框 | 十九节点使用112×104px卡片，编号与名称同排，保留状态和实际开始／结束日期；画布和依赖连线同步缩小。右侧节点详情继续显示上海时区完整时间。 |
| 查询按钮跟在筛选后 | 查询／重置紧跟紧急程度，底部对齐；窄屏自然换行，两个按钮保持一组。 |
| 单项销售内容 | 选项固定为工程、家具、设备、布线、集成，另有全部选项；按CRM源数组成员精确匹配。“设备”包含“布线+设备”，不将多项组合推算成集成。列表、详情和CSV仍展示真实组合。 |
| 移除查看列 | 全部项目和分组表移除操作／查看列，点击名称或行内普通区域进入详情；保留键盘入口，选择文字和横向拖动不打开项目。 |
| 紧凑按钮 | 项目管理和详情使用32px高、13px字号、6px圆角按钮，主操作蓝底、次操作白底灰边；分组保留选中态。 |
| 基本信息移位 | 已合并的基本信息位于项目信息页签首位，下接费用、需求文档、核算。默认流程页直接展示流程和任务；面板保持单实例，保留显式保存、失败输入、409冲突及离开保护。 |
| 统计改名 | 数据统计入口、页面标题、返回文案及可访问名称同步更新，原tab=overview链接不变。 |

项目性质仍为设备、家具、装修、图文、集成、其他六项；本次没有修改CRM数据或推算历史性质。

## 接口与兼容

- `GET /api/after-sales-2/presales/project-query` 增加 `crmSalesContentMatch=item`，与 `crmSalesContent` 一起使用，按授权CRM快照的 `integrationWorkTypes` 数组成员匹配。不传匹配方式时保留原完整组合匹配。
- `supportedFilters` 声明 `crmSalesContentMatch`，`options.crmSalesContentItems` 返回固定五项；原 `crmSalesContents` 组合选项继续保留。行数据补充 `crmSalesContentItems`，与组合文本使用同一源字段。
- 单项条件与其他条件取交集，列表、组内分页、全局去重汇总及完整CSV使用同一结果集。URL增加 `projectQuery_crmSalesContentMatch=item`。
- 旧URL继续完整匹配，通过“旧筛选：销售内容完整匹配……”说明展示，可单独清除；重新选择单项后切换新规则。
- 生产后端尚未发布新增单项能力，统一预览中该筛选显示未接入并禁用；已有旧条件可继续使用或清除。完整能力已在模拟浏览器及隔离PostgreSQL验证，未向旧后端发送新条件。
- 不新增模型或迁移。基本信息继续携带 `expectedDraftVersion`，保存失败和409保留输入，页签／导航／浏览器离开保护继续生效。

## 验证与截图

- 隔离PostgreSQL：项目查询、统计及资料专项 **68/68通过**，包含新单项匹配、完整组合兼容、条件交集、分页、分组去重、CSV及权限范围。[日志](verification/seven-feedback-2026-11-17/backend-postgres.log)
- 项目管理浏览器专项：**18个场景全部通过**（含父测试19/19）。检查1920／1440／1024及80%／100%／125%的等效CSS视口，覆盖32px按钮、112×104px流程框、日期、长名称、宽表、五种分组、URL恢复、整行／键盘打开、文字选择和拖动、失败重试、409及未保存保护；390px原手机入口回归通过。[日志](verification/seven-feedback-2026-11-17/browser-project.log)
- 相关回归首次49项中48项通过，1项历史人员测试仍在隐藏页签查找字段；已调整至实际页签后复测，项目详情与统计 **13/13通过**。其他通过项包括任务、产值分析、新旧入口、审核、回复草稿和请求竞态。[首次回归](verification/seven-feedback-2026-11-17/browser-regression-initial.log) · [详情与统计复测](verification/seven-feedback-2026-11-17/browser-detail-statistics.log)
- 专项初次运行修正了按钮底部对齐断言及移位后的页签定位；后一次运行遇到清理隔离容器引起的 `ERR_NETWORK_CHANGED`，稳定网络后18个场景完整复测通过。保留[首次记录](verification/seven-feedback-2026-11-17/browser-project-initial.log)及[网络中断记录](verification/seven-feedback-2026-11-17/browser-project-network-interrupted.log)。
- 前端构建、Django check、迁移检查通过，无模型迁移。构建保留现有第三方注释及包体积提示；浏览器统计测试保留现有PDF动态导入提示。[构建](verification/seven-feedback-2026-11-17/frontend-build.log) · [Django](verification/seven-feedback-2026-11-17/django-check.log) · [迁移检查](verification/seven-feedback-2026-11-17/migration-check.log)
- [统一预览健康及最新模块记录](verification/seven-feedback-2026-11-17/preview-status.json)；隔离测试容器已移除，未挂载生产数据或附件。

截图均为模拟接口数据，不导入正式系统：

| 页面 | 截图 |
| --- | --- |
| 项目列表与查询按钮 | [1920px](verification/seven-feedback-2026-11-17/project-list-1920.png) · [1440px](verification/seven-feedback-2026-11-17/project-list-1440.png) · [1024px](verification/seven-feedback-2026-11-17/project-list-1024.png) |
| 紧凑流程框 | [1440px](verification/seven-feedback-2026-11-17/project-flow-1440.png) · [1024px](verification/seven-feedback-2026-11-17/project-flow-1024.png) |
| 项目信息内的基本信息 | [1440px](verification/seven-feedback-2026-11-17/project-info-1440.png) · [1024px](verification/seven-feedback-2026-11-17/project-info-1024.png) |
| 交付时间及移除查看列 | [表格右侧](verification/seven-feedback-2026-11-17/delivery-no-action-column-1440.png) |
| 原手机入口 | [390px](verification/seven-feedback-2026-11-17/mobile-390.png) |

## 备份与发布边界

源码修改前确认 `backups/` 的底层为 `/dev/sda` XFS，UUID为 `b6a8a116-d267-4755-b300-758729d7750b`；备份位于 `backups/apps/after-sales-2/seven-feedback-20261117-070848/source-before.tar.gz`。

统一预览服务健康并读取最新前端模块；生产前后端保持健康。本轮未重建生产容器、发布后端、修改生产数据库或发送真实催办，预览确认后再安排正式发布。
