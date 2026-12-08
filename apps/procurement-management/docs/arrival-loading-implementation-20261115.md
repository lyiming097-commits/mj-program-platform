# 到货跟进及采购底层加载优化候选

> 发布状态：已于 2026-11-15 17:47（北京时间）配套正式发布，见[正式发布与上线核验](deployment-sync-warning-20261115.md)。以下保留开发阶段实现、预览和验收记录；其中待发布说明为历史状态。

本轮只生成采购前后端候选，不正式发布。不修改 Auth、共享鉴权中间件、正式服务容量或其他 App；保留工作树无关修改。

## 实现

- 到货跟进桌面、手机共用采购行独立分页：20／50／100 条。全局状态统计不受当前页、所选状态影响；候选覆盖授权账套完整范围；分组数量覆盖完整匹配结果，最后按采购行 ID 稳定排序。
- 列表批量准备到货、验货、退货、跟进、任务标签、交期和操作条件，不逐行调用完整采购详情。数量保留六位精确字符串，价格、金额沿用现有契约；历史合单不进入当前列表。
- URL 保存 `page/pageSize/planStatus/planFilters/planScope/planGroup/planSort/q`，保留账套及详情参数。条件变动返回第一页，文本防抖 300ms；身份、账套及请求序号共同防止过期响应覆盖。
- 手动刷新、写入后的列表刷新不加载完整模块。详情、跟进和退货先按采购行补齐采购上下文，再创建草稿。合同来源及合单任务筛选使用远程候选，合同选定任务后按需读取；保留原草稿和离开保护。
- 公司目录改用轻量快照元数据接口。库存主集合 SQL 每次请求只计算一次，页面 JSON 仍按当前页加载；实时预留、调拨、在途保持参与计算，没有跨请求库存计算缓存。
- 组织目录每次先通过现有部门搜索 `limit=1` 检查实时版本；同版本返回完整目录副本，变更时锁内重建。按服务地址和服务身份隔离，仅保存各身份当前版本；失败不回退旧目录。原正式会话校验及每次请求的岗位规则读取保持不变。
- 清理保留当前代、最新两代及一小时读取窗口，每批最多 2,000 条展示行及对应位置，每轮最多两秒，数据库互斥；空任务后一分钟不重扫。不使用 Django Collector 读取历史 JSON。列表、导出共用可读性判断，过期统一 `STOCK_SNAPSHOT_EXPIRED`。导出在 HTTP 响应前建立只读可重复读事务并预读首块，完整结束或关闭时释放。

## 接口

全部位于 `/api/procurement-management`，沿用正式会话和业务授权。没有数据库模型迁移。

| 路径 | 输入及输出 |
| --- | --- |
| `POST /purchase-followup/query` | `ledgerId`（null 为全部授权账套）、`page`、`pageSize`、`status`、`q`、`filters`、`scope`、`group`、`sort`、`timeZone`；返回 `items/page/pageSize/total/totalPages/tabs/groupMeta` |
| `POST /purchase-followup/filter-options` | 相同范围及 `field/optionQuery/optionPage`；每页 50 条 `value/label` 候选、`total/page/pageSize`，不受当前列表页及状态限制 |
| `POST /purchase-followup/export` | 相同查询及 `columns`；导出全部匹配行，保持列顺序、分组排序、CSV 公式防护 |
| `GET /tasks/options` | `ledgerId/mode=contract或merge/q/page/pageSize/ids`；精简 `value/label/description/id/number/name` 候选；`ids` 为逗号分隔 UUID。合同范围为已接收且未取消；合单保留原账套内任务范围 |
| `GET /inventory/warehouse-companies` | 当前完整快照的 `companies/snapshotId/asOf/refresh/preparing` 等元数据，不计算物料集合 |

`status`：`follow/all/todayExpected/todayActual/remaining/delayed/pendingInspection/inspection/returns/completed`。`scope`：`all/mine`。`group`：空、`supplier/taskId/category`。`sort`：`risk/expectedDate/supplier`。筛选字段沿用页面列，交期范围使用 `from/to`；候选与导出字段服务端校验。

## 性能对比

同一隔离 PostgreSQL 17 环境、确定性业务夹具：3,856 个附加目录项（总计 3,857）、56 条采购行，两账套。前后分别使用修改前冻结源码及候选源码；每组五次全新浏览器上下文，1440×900，同样的完成条件：首批至少 20 行可见、列表加载结束。组织与产品服务使用相同测试替身，每个 API 加入相同 80ms 传输延迟。生产数据及正式用户会话不参与本次测试。

| 指标 | 修改前 | 修改后 |
| --- | ---: | ---: |
| 五次首屏耗时 ms | 11120 / 6330 / 6210 / 5937 / 6052 | 6213 / 2283 / 2399 / 2353 / 2205 |
| 中位数 | 6,210 ms | 2,353 ms |
| 采购 API 请求 | 59 | 6 |
| 采购 API 响应正文 | 1,834,941 bytes | 36,938 bytes |
| 采购 API SQL | 249 | 24 |

中位数降低 **62.1%**，超过 50% 目标。首次冷编译样本也保留，没有排除慢样本。断言首屏不请求全量物料、员工目录、任务、BOM、生产单或库存汇总。此结果描述隔离链路，不能替代正式环境的真实用户测量。

证据：[原始对比及请求时间线](evidence/arrival-loading/performance/comparison.json)、同目录十份 HAR、十张截图；SQL 数通过隔离测试服务响应头记录，不在正式应用暴露调试接口。

## 验证

| 检查 | 结果 |
| --- | --- |
| 候选后端镜像 PostgreSQL 回归 | 41 项通过：到货分页、统计、候选、导出、精度、日期边界、权限、合并历史、查询次数；组织缓存并发及失败；库存原回归、字段对比、过期清理和并发导出；岗位与代理授权 |
| 追加清理复核 | 4 项通过，包含展示位置清理、数据库互斥、不加载历史 JSON；候选实现文件 SHA-256 与测试源码一致 |
| 真实目录缓存与请求上下文 | 另 2 项通过：缓存命中仍实时检查版本；岗位删除、部门调整、员工停用、代理有效身份和目录故障即时生效 |
| 前端单元测试 | 349 项通过 |
| 到货真实 API 浏览器 | 候选编译前端 3 项通过：1440×900、1024×768、390×844 分页、历史、刷新、错误重试、搜索、详情、手机跟进、旧响应、远程任务、新建合同及合单入口 |
| 既有实际页面 | 销售任务单 8 项、工作台分页 5 项、库存分页 3 项、范围与结算／供应商 3 项、筛选外框 2 项通过 |
| 共享选择器及外框 | 3 项通过，包含键盘、远程选项和控件高度／边框 |
| 构建 | Vite 构建与前后端候选镜像完成；Nginx 配置通过；迁移检查 `No changes detected` |

原始日志保留在 `docs/evidence/arrival-*.log`。既有 `range-filters.browser.test.mjs` 的六个旧原型用例，以及 `sales-upload.browser.test.mjs` 的旧目录／来源页用例失败；没有把完整历史浏览器套件称为全绿。相同业务通过上述真实 API 套件独立验证，既有夹具债务归入 PM-TEST-003。

截图：[1440×900](evidence/arrival-loading/arrival-1440x900.png)、[1024×768](evidence/arrival-loading/arrival-1024x768.png)、[390×844](evidence/arrival-loading/arrival-390x844.png)。[手机分页](evidence/arrival-loading/arrival-mobile-pagination.png)及 [候选联调日志](evidence/arrival-candidate-browser.log)已保存。

## 候选与发布边界

- 前端：`mj_program/procurement-management-frontend:arrival-loading-candidate-20261115`。
- 后端：`mj_program/procurement-management-backend:arrival-loading-candidate-20261115`。
- 镜像 SHA-256：前端 `f792f4e02137b24122d552b4e8a2ba8bb1f51aa4c0da90accded8bda32ee25c3`；后端 `e7b0406dc90030b2af29477b9daa24d40e193e7dfdecf5a2db3aec3b851fbda5`。
- 冻结构建上下文和 SHA-256 清单：`backups/apps/procurement-management/arrival-loading-20261115/`，存储已核实为新盘 `/dev/sda` XFS，UUID `b6a8a116-d267-4755-b300-758729d7750b`。没有正式数据库或附件写入。

[统一前端预览](https://oa.hzmaijie.com:4433/__preview/start?app=procurement-management)继续连接正式 API。**正式后端更新前，到货独立查询、远程任务候选及轻量公司目录新接口尚不可用；完整联调以隔离候选及截图为准。** 不增加候选后端路由、不放宽预览登录或授权。

待用户确认后，采购前后端一次性正式发布，并在新盘完成届时的数据库、附件、镜像及源码备份、健康检查和上线验证。本轮未正式部署；正式前端、后端及两个 worker 仍保持原镜像且 healthy。

实现没有新增业务校验、授权或数据完整性的临时绕过。保留旧库存无分页接口兼容（既有 PM-INV-005）；历史浏览器夹具的后续维护归入既有 PM-TEST-003，优先级 P2。
