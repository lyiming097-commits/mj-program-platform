# 采购结算主列表填满剩余视口（2026-11-26）

> 发布更新：本专项已随 `all-pending-20261126-054105` 配套正式上线；后文“未发布／旧后端待更新”保留为开发阶段记录。当前状态及验证边界见[正式发布记录](deployment-all-pending-20261126-054105.md)。

桌面结算的待申请、申请记录、辅费台账、发票台账、待补发票、付款草稿和员工垫付共七类主列表，现统一填满工作区下方剩余空间。页签、统计卡、工具栏和提示自然占高；表格内部滚动，分页保留在列表卡片底部，待补发票的批量操作栏另行占位。少量数据仍为正常行高，不补空白行。

根因是 `settlement-v3.css` 中主列表卡片原为 `flex: 0 1 auto`，有空余高度时不会伸展。本次仅在 `min-width: 768px` 范围，为结算根节点的直接主列表卡片设置 `flex: 1 1 auto`，允许表格以 `min-height: 0` 收缩，并让错误提示保留自然高度。沿用既有纵向 Flex、高度链、DataTable、空态定位和分页，不增加 JavaScript 高度测量或顶部固定偏移。弹窗、详情表格和小于 768px 的原样式不变；无接口、页数、权限、数据库或业务逻辑改动。

验证结果：

| 检查 | 结果 |
| --- | --- |
| 七类列表 × 1440、1024、768px | 21 项浏览器用例通过；每项覆盖首次加载、2 行、空数据、20 行、刷新保留结果、失败重试及 650／1080px 高度变化 |
| 列表滚动和批量操作 | 固定表头、横向浏览、分页可见、内部纵向滚动通过；三个宽度均验证待补发票选择栏预留空间 |
| 门户嵌入与详情 | 1 项通过；覆盖页签、表头筛选、刷新、前进后退、详情打开关闭；详情表格仍保持 45dvh 上限 |
| 现有来源单据筛选 | 5 项通过；覆盖三种宽度、来源切换、清除、失败重试、账套变化及隔离导出 |
| 相关结算单元 | 6 项通过 |
| 正式配置隔离构建 | 通过，显式指定 `server.env.docker`，使用统一 `frontend-release.py build` 入口 |
| 旧样式对照 | 同一 1440px 加载用例按预期失败：卡片底部 604.5px，工作区应到 878px，证实回归测试能识别原问题 |

最终浏览器记录包含 200 组几何测量。1440×900 的待申请列表在加载、2 行与空数据时，表格均为 501px 高，卡片底部均为 878px；数据行保持 42px。768×650 的工具栏换行后，表格收缩到约 172px，分页仍可见。截图已人工核对。业务请求使用隔离的 Playwright API 路由，未向生产 API 进行模拟写入；未以自动化夹具冒充真实用户授权验收。小于 768px 仅通过样式作用域核对保持，不新增手机适配。

源码初始备份、隔离源码、构建产物、输入摘要、测试日志、截图和测量保存在新盘：`backups/apps/procurement-management/settlement-viewport-20261126-021158/`。写入前后均确认底层为 `/dev/sda`、XFS、UUID `b6a8a116-d267-4755-b300-758729d7750b`。保留全部无关修改；冻结后出现的独立结算约定禁用提示补充也已纳入最终构建，未覆盖或回退该修改。

证据：[布局浏览器](../../../backups/apps/procurement-management/settlement-viewport-20261126-021158/evidence/browser-final.log)、[筛选浏览器](../../../backups/apps/procurement-management/settlement-viewport-20261126-021158/evidence/filters-final.log)、[单元检查](../../../backups/apps/procurement-management/settlement-viewport-20261126-021158/evidence/unit.log)、[构建](../../../backups/apps/procurement-management/settlement-viewport-20261126-021158/evidence/build-delivery.log)、[测量](../../../backups/apps/procurement-management/settlement-viewport-20261126-021158/evidence/viewport-measurements.json)、[源码和预览核验](../../../backups/apps/procurement-management/settlement-viewport-20261126-021158/evidence/source-verification.json)。同目录保留三种宽度的七类列表截图及旧样式失败证据；初期调试日志不计入最终通过数。

[统一前端预览](https://oa.hzmaijie.com:4433/__preview/start?app=procurement-management) 已读取新样式，预览健康，匿名入口和模块仍返回 401。预览继续沿用生产登录、权限和 API；本次没有切换正式资源或运行镜像。待用户确认预览后，再按既定流程统一冻结采购待发布版本并正式发布。

无新增技术债务、临时业务妥协或待修复项。既有大分块提示保持原优先级；本次不扩展到弹窗明细或其他业务工作区。后续待办为预览确认及正式发布，优先级 P1。
