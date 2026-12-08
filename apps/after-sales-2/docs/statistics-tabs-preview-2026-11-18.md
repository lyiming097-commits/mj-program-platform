# 数据统计双子页签预览交付

2026-11-18。本轮仅修改桌面前端并更新统一预览，尚未正式发布，无后端接口、模型或迁移变更。

[打开统一前端预览](https://oa.hzmaijie.com:4433/__preview/start?app=after-sales-2)，进入“售前服务 → 数据统计”。

## 页面与状态

- 主导航保持“项目管理、任务中心、数据统计”。数据统计顶部改为“数据总览、产值统计”两个紧凑子页签，默认数据总览。
- 数据总览显示经营概览、年份／周期／统计口径、指标、图表和近期项目；右侧保留人员工作量入口。
- 产值统计显示独立筛选、项目数量、面积计分、金额确认、个人面积汇总及维护、导出、打印操作。
- 两个组件按需首次加载，访问后保留实例；隐藏页签停止轮询，切换不清空已有内容。各自筛选、分页和表格横向滚动独立保留。
- 沿用 `tab=overview/output`、`overview*`、`money*` 参数；浏览器前进后退恢复筛选。子页签滚动位置分别保存在当前浏览器历史状态，刷新后等待异步内容就绪再恢复。
- 旧 `tab=statistics` 进入数据总览；`moneyType=person` 的旧统计链接进入产值统计并定位个人汇总。手动选择子页签后清除旧定位参数，避免再次跳转。
- 子页签复用现有样式和原生按钮，提供 tablist／tabpanel 关系、选中态、左右键及 Home／End 切换。计分编辑和所有导航沿用未保存保护，保存中禁止切换。

## 验证

所有浏览器接口均为本地模拟，不写生产测试数据或发送真实催办。

- 项目平台浏览器专项通过：默认子页签、内容隔离、独立筛选、旧链接、键盘操作、详情返回、隐藏页签轮询、DOM 保留、切换／历史／刷新滚动恢复；计分失败、409 输入保留、放弃确认和保存；原金额确认、任务回复和手机入口回归。[平台专项日志](verification/statistics-tabs-2026-11-18/platform.log)。
- 分页补充验证：金额明细每页数量在子页签切换、浏览器前进后退和刷新后恢复。[分页日志](verification/statistics-tabs-2026-11-18/pagination.log)。
- 面积与会话专项：公式配置、固定规则、历史配置、权限撤销、静默刷新、完整 CSV 与打印，以及钉钉同身份续期、权限移除和代理切换。[回归日志](verification/statistics-tabs-2026-11-18/regression.log)。
- 两个子页签检查 1920／1440／1024 宽度及 80%／100%／125% 缩放，页面没有横向溢出；原 390px 手机入口保留。
- 配置预检和统一前端构建通过，显式使用 `server.env.docker`；构建产物位于 `frontend/artifacts/statistics-tabs-build/`，未替换生产资源。已有分包体积与 VueUse 注释警告保留。[构建日志](verification/statistics-tabs-2026-11-18/build.log)。

截图使用模拟项目，仅用于展示页面布局：

| 子页签 | 1920px | 1440px | 1024px |
| --- | --- | --- | --- |
| 数据总览 | [截图](verification/statistics-tabs-2026-11-18/statistics-overview-1920.png) | [截图](verification/statistics-tabs-2026-11-18/statistics-overview-1440.png) | [截图](verification/statistics-tabs-2026-11-18/statistics-overview-1024.png) |
| 产值统计 | [截图](verification/statistics-tabs-2026-11-18/statistics-output-1920.png) | [截图](verification/statistics-tabs-2026-11-18/statistics-output-1440.png) | [截图](verification/statistics-tabs-2026-11-18/statistics-output-1024.png) |

## 备份与运行核验

- 修改前源码及逐文件 SHA-256：`backups/apps/after-sales-2/statistics-tabs-20261118-052757/`。写入前后核验底层为 `/dev/sda`、XFS、UUID `b6a8a116-d267-4755-b300-758729d7750b`，未回退系统盘。
- 统一预览的当前源码模块返回 200，包含两个新子页签；未登录的公开预览入口仍返回 401，登录及业务权限保持原契约。
- 正式前后端容器运行健康，本轮未重启、发布或迁移。前端启动时间为 `2026-11-18T02:50:15.9151973Z`，后端为 `2026-11-18T02:50:08.46012414Z`。
- 修改局限于本 App 的两个前端组件、现有浏览器测试及交付文档，保留其他应用和工作树已有修改。预览确认后再安排正式发布。
