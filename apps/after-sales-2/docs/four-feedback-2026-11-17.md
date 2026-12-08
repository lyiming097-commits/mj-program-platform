# 项目管理四项优化预览（2026-11-17）

本轮交付[统一前端预览](https://oa.hzmaijie.com:4433/__preview/start?app=after-sales-2)，进入“售前服务 → 项目管理”查看。**尚未正式发布**，生产容器未重建。

## 页面行为

| 调整 | 实现 |
| --- | --- |
| 金额对齐 | 全部项目及四种分组的金额表头、数值统一左对齐并使用相同内边距；保留万元单位、精度、固定名称列和表内滚动。 |
| 项目类型 | 筛选、全部类型、分组入口、列表、基本信息及后端项目CSV表头改为“项目类型”；六项选项、内部nature/natures参数及历史兼容不变。 |
| 销售内容筛选 | 桌面删除该下拉，列表和摘要继续展示真实组合。旧链接的完整组合／单项条件以可清除说明展示，并继续用于查询和导出；旧后端不支持时明确提示并允许清除。 |
| 原位编辑 | 基本信息仍在“项目信息”页签首位，仅一个面板。默认只读；“编辑资料”直接开放教学楼、教室数量、总面积、设计面积、空间数量，切换为保存／取消；金额和类型只读。 |
| 更多资料 | 保留项目等级、紧急程度、预计招标时间。资料整体携带expectedDraftVersion保存，保留未改字段；两个数量独立保存，空值与0分别处理。 |
| 保存保护 | 取消修改先确认；失败和409保留输入；保存中禁用重复提交及离开。沿用页签、导航、历史返回及浏览器离开保护。旧后端未声明的新字段显示未接入并禁用，无维护权限时只读。 |
| 同步提示 | 隐藏项目管理正常的“正在后台同步CRM项目”提示；保留自动同步和刷新、查询加载、真实错误及重试。 |

只调整桌面售前平台，手机原入口与页面保持原有实现。没有新增接口、模型或数据库迁移，没有修改CRM数据或业务权限。

## 验证

- 独立临时PostgreSQL容器使用tmpfs数据目录及本机临时端口，未挂载生产数据库、附件或凭据，测试后已移除。项目查询及项目资料专项 **48/48通过**，覆盖查询、权限范围、CSV、数值校验、版本和审计。[后端日志](verification/four-feedback-2026-11-17/backend-tests.log) · [隔离环境记录](verification/four-feedback-2026-11-17/isolated-postgres.json)
- 项目管理专项 **20个场景通过（含父测试21/21）**：原位编辑、只读权限、保存／取消、独立数量、清空和0、非法值、失败重试、409输入保留、提交中保护、浏览器离开、销售内容旧条件、静默同步轮询、类型筛选、五种分组、金额边界、拖动及键盘、URL恢复和手机入口。[完整日志](verification/four-feedback-2026-11-17/project-management-browser.log)
- 相关浏览器回归 **29/29通过**，涵盖项目查询／详情、请求竞态、新旧入口、任务、核算及产值分析。[回归日志](verification/four-feedback-2026-11-17/related-browser.log)
- 截图复核后统一编辑／只读标签字号及字段起点，原位编辑与保存后历史记录两个场景在独立网络命名空间复测通过（含父测试3项通过，其余已完整通过的18场景跳过）。[基本信息复测](verification/four-feedback-2026-11-17/basic-editor-browser.log)；复用主专项原始场景及mock接口。检查1920／1440／1024宽度，按80%／100%／125%缩放换算CSS视口；回归390px原手机入口。截图均为模拟数据，未向生产写入测试记录或发送催办。
- 初次专项发现两处旧测试断言不适用：类型源值顺序及跨手机断点后重新进入只读态；已更新断言并完整复测通过，保留[首次日志](verification/four-feedback-2026-11-17/project-management-browser-initial.log)。
- 标签视觉调整后的复测中，Chromium两次在页面刷新时报告`ERR_NETWORK_CHANGED`；随后将浏览器和本地Vite放入独立网络命名空间，两个相关场景复测通过。保留[完整复测中断日志](verification/four-feedback-2026-11-17/browser-final-network-interrupted.log)与[定向复测中断日志](verification/four-feedback-2026-11-17/browser-recheck-network-interrupted.log)，没有跳过或放宽业务断言。[验证汇总](verification/four-feedback-2026-11-17/summary.json)
- [前端构建](verification/four-feedback-2026-11-17/frontend-build.log)、[Django检查](verification/four-feedback-2026-11-17/django-check.log)、[迁移检查](verification/four-feedback-2026-11-17/migration-check.log)通过。构建保留已有包体积提示。

## 截图

| 页面 | 截图 |
| --- | --- |
| 项目列表 | [1920px](verification/four-feedback-2026-11-17/project-list-1920.png) · [1440px](verification/four-feedback-2026-11-17/project-list-1440.png) · [1024px](verification/four-feedback-2026-11-17/project-list-1024.png) |
| 金额表头和数字 | [表格右侧](verification/four-feedback-2026-11-17/amount-alignment-1440.png) |
| 基本信息只读 | [1440px](verification/four-feedback-2026-11-17/project-basic-read-1440.png) · [1024px](verification/four-feedback-2026-11-17/project-basic-read-1024.png) |
| 基本信息原位编辑 | [1440px](verification/four-feedback-2026-11-17/project-basic-edit-1440.png) · [1024px](verification/four-feedback-2026-11-17/project-basic-edit-1024.png) |
| 原手机入口 | [390px](verification/four-feedback-2026-11-17/mobile-390.png) |

## 交付边界与备份

统一预览健康且已读取最新前端模块，生产前后端保持原镜像和启动时间，均健康。[核验记录](verification/four-feedback-2026-11-17/preview-status.json)

预览连接生产API，沿用登录、权限及审计。目前生产接口已支持本轮可编辑字段。**后端CSV表头的新文案尚未正式发布，因此预览下载的生产CSV仍可能显示“项目性质”**；新版“项目类型”表头已通过隔离后端验证，正式发布后生效。其余筛选和金额语义不变。

修改前已核验`backups/`位于指定新盘`/dev/sda` XFS，UUID为`b6a8a116-d267-4755-b300-758729d7750b`。源码回滚备份为`backups/apps/after-sales-2/four-feedback-20261117-080354/source-before.tar.gz`，挂载记录与备份同目录。代码差异见[改动清单](verification/four-feedback-2026-11-17/changed-files.json)及[补丁](verification/four-feedback-2026-11-17/source-changes.diff)。本轮不部署生产，预览确认后另行发布。

## 正式发布更新

本轮已按用户“正式发布”授权于2026-11-17 16:39:29（Asia/Shanghai）完成前后端上线，CSV“项目类型”新表头已生效。上述“仅预览／尚未发布”描述交付当时的状态，当前以[正式发布记录](four-feedback-release-2026-11-17.md)为准。
