# 备料节点关联生产任务

已下发生产任务的状态原本只在“车间生产”办理窗口内展示，备料节点正文仅有产品、仓储预留和关联合同。浏览器回归传入有效生产单和待排产事实时，正文仍找不到“关联生产任务”，确认是展示入口缺失。

桌面正文增加默认展开的紧凑清单：生产单号、所属产品、物料名称与编码、车间、下发及生产状态、完成／计划数量，以及对应操作。待下发草稿可直接“下发生产任务”，核对工艺及领料；已下发记录“查看生产进度”，直接进入执行任务抽屉，多车间在抽屉内切换。复用现有确认窗口及执行任务抽屉的办理、权限和离开保护；查看清单不会增加接口请求或创建执行登记。窄分栏自动换行，手机维持原有页面。直接下发的补充回归见 [生产任务直接下发](production-direct-issue.md)，中间弹窗移除见 [生产执行详情直接打开](production-progress-drawer.md)。

关联通过 `productionOrderIds/productionLineIds` 和产品、拆分标识保留，不能只按物料编码连接。取消单不展示；缺少编码或执行关联时禁用查看入口。数量使用生产明细实际计划，包含额外备库、保留六位小数；多车间沿用同一明细完成量的最小值，委外完成量单独排除。下发不修改物料到位或产品齐套率。

针对性验证：

- `frontend/tests/task-production-orders.test.js`：产品与拆分关联、取消单、重复事实、缺失关联、额外备库精度、委外与内部生产完成量分离、生产状态。
- `frontend/tests/task-production-orders.browser.test.mjs`：1440、1024、390px，正文展示、状态更新、查看进度并关闭、产品筛选、400px 窄分栏无横向溢出、手机布局及无额外写请求。
- `frontend/tests/production-preparation.integration.test.mjs`：真实 Django API 登记、下发后刷新，在正文查看关联单号及“已下发，待排产”，并打开原进度窗口。
- `business_tests/test_task_production_links.py` 及既有 `test_production_preparation.py`：详情投影、额外备库、取消单、委外与内部生产完成量、多车间及历史记录。
- 前端构建、Django system check。

2026-11-10 验证结果：11 项前端领域测试、3 项独立浏览器场景、7 项后端测试通过；5 项真实 API 生产场景均已验证通过，其中排单计划场景修正了等待加载完成前就断言内容的测试竞态，并与新增的正文关联场景一起重新通过。构建与 system check 通过。

本次后端和真实 API 浏览器验证使用自动清理的隔离 SQLite 与当前模型建表，明确初始化测试公共设置；未修改开发数据。标准历史迁移建库仍被既有 `NewResourceFault has no field named 'ledger'` 阻断，本次没有修改该迁移链，因此上述验证不代表历史迁移升级通过。

隔离浏览器截图：[1440px](evidence/preparation-production-links/desktop-1440.png)、[1024px](evidence/preparation-production-links/desktop-1024.png)。
