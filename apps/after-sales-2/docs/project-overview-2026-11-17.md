# 项目交付时间、批量折叠和项目概况交付（2026-11-17）

> 状态更新：本项改造已于 2026-11-17 随前后端正式发布。见[正式发布记录](presales-improvements-release-2026-11-17.md)。以下保留开发及预览交付时的记录。

本轮仅交付统一前端预览，未正式部署前后端，未修改 CRM 原始数据或生产业务记录。

## 查看入口

打开 [统一前端预览](https://oa.hzmaijie.com:4433/__preview/start?app=after-sales-2)，沿用原登录及预览资格，进入 **售前服务 → 项目管理**。

## 完成内容

- 项目列表在“任务”和“操作”之间增加 150px 的“项目预计交付时间”列，全部项目及四种分组使用相同列；固定项目名称、表内滚动、键盘浏览及拖动防误点击保持可用。
- 交付时间取 CRM 商机信息的 `projectTime`，例如 `2026-12` 显示为 `2026年12月`。不补成某日，不使用预计成交、招标或服务任务日期替代；详情摘要同步展示，CSV 在末尾追加年月列，保留旧列顺序。
- 全部展开／全部折叠位于筛选区下方、全局汇总行右侧，对当前分组方式的全部分组生效，包括未加载的分组分页。组名、数量和金额保留；可单独改变某组，查询、刷新、详情返回和浏览器历史均恢复状态。
- 项目概况保留现有文字和历史立项资料兼容，增加项目总面积、设计面积、独立空间数量及“保存资料”。概况采用显式保存；项目信息页继续自动保存，显示同一份已保存数据。
- 空间数量与教室数量分别维护，无自动复制或回填。空值与零值分开显示，权限不足时只读。失败和 409 冲突保留填写，重新读取前确认放弃；保存期间阻止重复提交和离开。
- 项目等级、紧急程度集中显示在顶部摘要右侧，空间不足时换行，不遮挡长项目名。现有维护入口保留；手机和小程序界面不变。

两处资料编辑入口共享项目返回的当前版本，通过 dirty/busy 状态阻止交叉保存。概况只提交面积、空间数量及接口要求的原项目等级，不清空教学楼、教室数量、紧急程度等其他已存资料；完整业务编辑器也保留空间数量。

## 接口与状态

| 位置 | 新增或扩展 |
| --- | --- |
| CRM 授权同步快照 | 增加 `projectTime`；同步缓存版本由 v7 更新为 v8，旧快照按正常授权同步刷新。 |
| `GET presales/project-query` | 项目行增加 `crmProjectTime`；CSV 末列为“项目预计交付时间”，值保留 CRM 年月文本。 |
| 项目详情响应 | 同名 `crmProjectTime` 取自 CRM 快照，与列表一致。 |
| 项目更新请求 | `presalesProjectInfo.spaceCount`，存入 `businessData.projectInfo`；继续携带 `expectedDraftVersion`，沿用事务、权限及审计。 |
| 字段能力 | `supportedPresalesProjectInfoFields` 增加 `spaceCount`；旧客户端省略时保留已存值。 |
| URL | 沿用 `projectQuery_collapsedGroups`；增加 JSON 数组 `projectQuery_collapsedModes` 和 `projectQuery_expandedGroups`，分别记录默认折叠方式及单组展开例外。 |

空间数量接受 `null` 或 0 至 9007199254740991 的整数；面积沿用原非负、最多两位小数校验。不新增模型或数据库迁移，不跨应用读取数据库。

**预览连接生产 API。** 交付时间缺少新响应字段时显示“未接入”；已接入但空值显示“未填写”。旧后端未声明 `spaceCount` 时禁用空间数量编辑，已有面积仍可保存。完整新能力在隔离数据库和模拟接口中验证；截图中的项目、人员和数值均为测试资料。

## 验证记录

- 隔离 PostgreSQL 17：106 项核心测试全部通过，覆盖 CRM 同步、查询、权限、完整导出、资料校验、旧客户端及版本冲突。[日志](verification/project-overview-2026-11-17/backend-postgres-tests.log)
- 隔离 SQLite：同组 106 项通过。[日志](verification/project-overview-2026-11-17/backend-tests.log)
- 统计、核算及月报回归：38 项中 35 项通过，3 项仅 PostgreSQL 的原有并发测试在 SQLite 下按既有标记跳过。[日志](verification/project-overview-2026-11-17/backend-regression-tests.log)
- 项目管理浏览器专项：16 项全部通过，覆盖交付年月列、跨分组分页的批量折叠、单组例外、历史恢复、显式与自动保存协调、零值、清空、非法输入、失败重试、冲突、只读和旧后端。[日志](verification/project-overview-2026-11-17/browser-project-tests.log)
- 相关浏览器回归 36 项全部通过，覆盖原入口、旧链接、详情、任务、侧栏及产值分析，测试进程正常退出（0）。[日志](verification/project-overview-2026-11-17/browser-regression-tests.log)
- 前端构建通过；保留已有包体积提示。Django check 无问题，迁移检查无变化，统一预览健康接口正常。[构建日志](verification/project-overview-2026-11-17/frontend-build.log) · [检查日志](verification/project-overview-2026-11-17/checks.log)

浏览器用模拟接口验证，不创建生产测试数据，不发送真实催办。1920、1440、1024 宽度检查了 80%、100%、125% 缩放等效的 CSS 视口；1024/125% 约为 819 CSS px，按原 841px 分界使用窄屏表现。原 390px 手机入口也有回归。

## 截图与备份

| 画面 | 截图 |
| --- | --- |
| 交付时间列及批量按钮 | [1440px](verification/project-overview-2026-11-17/delivery-column-1440.png) |
| 顶部标签与项目概况 | [1920px](verification/project-overview-2026-11-17/overview-1920-zoom-1.png) · [1440px](verification/project-overview-2026-11-17/overview-1440-zoom-1.png) · [1024px](verification/project-overview-2026-11-17/overview-1024-zoom-1.png) |
| 项目列表 | [1920px](verification/project-overview-2026-11-17/feedback-list-1920-zoom-1.png) · [1024px](verification/project-overview-2026-11-17/feedback-list-1024-zoom-1.png) |
| 原手机入口 | [390px](verification/project-overview-2026-11-17/feedback-mobile-390.png) |

修改前源码备份：`backups/apps/after-sales-2/project-overview-20261117-052800/source-before.tar.gz`。写入前已核实 `/dev/sda`、XFS、UUID `b6a8a116-d267-4755-b300-758729d7750b`，实际位于指定新盘。应用原有未发布工作及其他应用改动均保留。
