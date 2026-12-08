# 移除历史供货商品

发布更新：本功能已随采购应用全部冻结改动于北京时间 2026-11-17 10:58:18 配套正式发布，前后端及两个 worker 健康，0080 迁移完成。当前状态及回退边界见[正式发布记录](deployment-all-pending-20261117-022404.md)；下文“仅预览”“旧后端”或“待发布”是实现阶段的历史记录，不代表当前线上状态。

日期：2026-11-17。采购应用前后端已移除专用功能；前端进入统一预览，后端使用隔离环境验证，尚未正式部署。

## 实现与边界

- 桌面和手机均移除“历史供货商品”页签、表格、筛选及计数，桌面往来概览移除“供货商品”摘要和跳转入口。结算约定直接占满整行，不保留空列。
- 清理对应的前端状态、组件参数、请求方法及专用样式。供应商详情只加载概览、订单、流水和合作约定，不再请求历史商品接口。
- 旧链接 `tab=products` 复用无效页签回退规则，显示往来概览，保留供应商及日期条件；刷新和前进、后退仍可使用。
- 按用户后续明确要求，同时删除后端 `GET /api/procurement-management/supplier-relations/{supplierId}/products` 路由、`SupplierProductsView` 视图、`queries.products` 专用聚合函数和导入引用，不再保留旧客户端兼容实现。正式发布该后端后，旧接口返回 404，仍打开旧页面的客户端须刷新使用新版页面。
- 未修改数据库、历史采购、结算统计或供应商推荐规则，无新增迁移。供货关系、按历史订单建议价格及下单补充供货关系仍使用各自独立实现。
- 更新原供货关系、往来概览及筛选回归，让它们通过采购订单页签验证公共外壳和导航；新增三个尺寸下的旧链接、网络请求及历史数据保护检查。

回归时另发现当前目录刷新失败会清空已加载目录，与已有交互契约不符。本次在同一用户会话、同一日期范围内恢复刷新前目录，显示失败及重试入口；日期或身份变化时不恢复其他范围的目录，成功后的缓存与业务数据仍按原流程更新。已增加失败换日期及重试的真实接口检查。

## 前端阶段验证记录

浏览器使用回环地址、临时 SQLite 数据库和媒体目录、固定 Auth 目录以及真实 Django 业务接口；结束后清理隔离服务。未向生产 API 写入测试业务数据。

| 检查 | 结果与证据 |
| --- | --- |
| 前端单元测试 | 最终 373 项全部通过，见 [unit-final.log](evidence/supplier-products-removal-20261117/unit-final.log) |
| 前端构建 | 最终构建成功，见 [build-final.log](evidence/supplier-products-removal-20261117/build-final.log)，保留既有大分包提示 |
| 往来概览及移除专项 | 当时 9 项通过，含三种尺寸、旧链接、前进后退、参数保留、不请求历史商品及当时兼容接口结果不变；此后按用户要求移除后端，最新断言见下节，旧证据见 [browser.log](evidence/supplier-products-removal-20261117/browser.log) |
| 供货关系回归 | 修复后整套复测 5 项通过、1 项页面初始化超时，见 [整套复测](evidence/supplier-products-removal-20261117/browser-supplies-retest.log)；该项随后定向复测通过（其余 5 项按名称跳过），见 [最终定向复测](evidence/supplier-products-removal-20261117/browser-directory-final.log)。6 个场景均有通过记录，未将整套复测记为全绿 |
| 相关筛选及目录 | 2 项通过，覆盖订单、流水、约定、目录搜索与选择、路由恢复及窄屏折叠；1 项无关偏好检查按名称筛选跳过，见 [range-browser.log](evidence/supplier-products-removal-20261117/range-browser.log) |
| 统一预览 | 代理健康，运行中的采购 Vite 已返回移除后的四个模块，公网匿名入口为 401，见 [preview.json](evidence/supplier-products-removal-20261117/preview.json) |

供货关系回归覆盖新增、启停、首选、保存、草稿离开保护、刷新、失败重试、日期变化、公共目录与导航、手机入口，以及新采购合同建议和人工清空保护。前端阶段曾验证原兼容接口结果不变；本轮已用接口退役及采购订单明细保留断言替代，采购订单和往来金额继续查询。

首轮暴露的目录失败保护已修复，旧测试的重试按钮定位同步当前“重试目录”文案；测试辅助函数补充就绪失败时的页面地址、内容和浏览器错误诊断，并清理失败上下文。一次初始化超时的原因尚未定位，补充到既有 [PM-TEST-003](../TECHNICAL_DEBT.md)，保持 P2；定向复测成功不替代对该测试可靠性问题的后续处理。

截图已人工检查：

- [1440×900](evidence/supplier-products-removal-20261117/overview/removed-1440.png)
- [1024×768](evidence/supplier-products-removal-20261117/overview/removed-1024.png)
- [390×844](evidence/supplier-products-removal-20261117/overview/removed-390.png)

## 后端移除验证记录

本轮没有修改前端业务源码，沿用上节已完成的构建与单元验证；更新了真实接口浏览器测试中的旧兼容断言，并重新运行整个往来概览套件。原先的接口结果不变检查已替换为真实 HTTP 404 和历史采购订单（含产品明细）在页面操作前后结果一致检查。

| 检查 | 结果与证据 |
| --- | --- |
| 后端供应商回归 | 隔离内存 SQLite、完整迁移，运行 `test_supplier_relations`、`test_supplier_overview`、`test_supplier_imports`、`test_supplier_supplies` 和 `test_supplier_performance`：42 项中 41 项通过，1 项既有数据库排序断言失败，未记为全绿，见 [backend-removal.log](evidence/supplier-products-removal-20261117/backend-removal.log) |
| 失败项对照 | 原样恢复本次删除的聚合函数、视图及路由至隔离测试进程内存，当前版本和移除前版本均在同一断言失败；为缩短对照初始化，两者均使用当前模型并禁用本地数据迁移，未改工作树或正式服务，见 [backend-baseline-comparison.log](evidence/supplier-products-removal-20261117/backend-baseline-comparison.log) |
| Django 检查及迁移一致性 | `check` 无问题，`makemigrations --check --dry-run` 无变化，见 [backend-checks.log](evidence/supplier-products-removal-20261117/backend-checks.log)；本次无模型或迁移改动 |
| 完整往来概览浏览器回归 | 9 项全部通过，包含 1440×900、1024×768、390×844 的接口退役、历史数据保护、旧链接、日期、刷新、前进后退和键盘操作，以及导入导出、撤销、订单详情、结算及约定维护，见 [browser-backend-removal.log](evidence/supplier-products-removal-20261117/browser-backend-removal.log) |
| 调用方核查 | 仓库业务源码中不再有 `SupplierProductsView`、`queries.products` 或旧路由的有效实现及调用；旧路径仅保留在退役测试和说明中。共享订单查询、往来统计及供货关系实现保留 |

失败项为 `SupplierDirectoryPerformanceTests.test_priorities_blank_defaults_notes_cross_ledger_and_frozen_orders`：夹具期望无下单日期订单的“冻结合同条款”优先，但 SQLite 降序将空日期排后，实际选中“带日期条款”。测试注释针对 PostgreSQL 的空值排序，当前详情和批量查询均遵循所用数据库排序。此次删除未触及该逻辑，移除前后均复现；补充到既有 PM-TEST-003（P2），后续按数据库后端设计等价夹具，不为测试改业务取值顺序。本次未运行 PostgreSQL 专项，不将 SQLite 结果表述为 PostgreSQL 验收。

## 交付状态

[统一前端预览](https://oa.hzmaijie.com:4433/__preview/start?app=procurement-management)继续连接生产 API，沿用现有登录、权限及审计；页面不再调用历史商品接口，现有生产后端可配合预览。专用后端代码删除仅在隔离环境生效，生产旧接口须随统一发布退役。

正式发布尚未执行，待用户确认预览后按既定规则统一发布采购及相关依赖的待发布改动，并完成新盘备份、健康检查及上线验证。保留所有无关工作树修改。

本次无新增业务实现技术债务、无临时妥协，专用后端实现已按最新要求删除。测试初始化可靠性沿用上述既有 P2 维护项。优先完成预览确认，再安排正式发布。
