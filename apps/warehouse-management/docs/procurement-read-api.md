# 采购内部事实读取接口

实现位于 `backend/warehouse_management_api/integrations/procurement/read_api/`。与既有来源导入及回传共用公司、仓库、物料和来源绑定。

2026-11-18 待发布：同路径新增服务鉴权 **POST 读取**，JSON 请求 `{ "materialCodes": ["编码"], "limit": 500, "cursor": null }`。目标编码须为非空数组，最多 5,000 个（校验输入条数后去重排序）；单页 1–500 条，默认 200。首请求一次生成完整目标集的不可变快照，后续页必须携带完全相同的规范化目标集；改变顺序可以，增删编码会拒绝。快照、内容签名、范围签名、时间、公司目录和十分钟有效期沿用 GET。缺失物料以 `matched:false` 返回，与零库存区分；不接受账套、未知参数或用户 Cookie 授权。现有 GET（最多 200 个过滤编码）保持兼容，不新增迁移。采购只有收到首请求明确 `405` 才退回旧 GET 完整快照，不在其他错误时降级。验证和配套发布步骤见[零部件采购计算优化](../../procurement-management/docs/parts-load-optimization-20261118.md)。

2026-11-14：库存汇总及五个旧读取接口改为索引明细分页。快照元信息只保存总行数、范围、签名、公司目录和读取时间；明细在独立表按快照与序号保存，每页只查询、传输和解析当前页。旧接口继续使用原 `after` 键游标，通过唯一键定位序号后按序号范围读取，避免数据库排序规则改变既有顺序。URL、默认每页 200／上限 500、十分钟有效期和接口响应保持原契约。迁移 `warehouse_procurement.0009_indexed_snapshot_rows` 升降级均只使临时读取快照失效，不修改物料、库存、业务单据、公司绑定或导出版本事实。实现、验证与发布注意事项见 [采购读取快照分页修复](procurement-snapshot-pagination-20261114.md)。

2026-11-05 新增服务鉴权 `GET /api/internal/warehouse-management/v1/procurement/inventory-summary`，独立读取全部公司，禁止传入 `ledgerId`；不要求采购账套与公司绑定。按物料输出六位小数合计及公司、仓库明细，停用范围仍展示但不参与分配，零库存与未匹配编码分开返回。响应带读取时间、范围／内容签名及完整快照分页；首次 PostgreSQL 查询使用 REPEATABLE READ，后续页复用持久快照，游标有效十分钟。可用 `materialCodes` JSON 数组过滤最多 200 个编码，`limit` 默认 200、最多 500。迁移 `warehouse_procurement.0003_global_inventory_summary` 只增加独立分页快照。

采购使用全局共享物理库存身份，不累加多个账套的历史快照。详细契约与开发容器真实联调记录见 [全公司库存验收](../../procurement-management/docs/global-inventory-acceptance.md)。以下五个旧接口继续保留原账套范围。

`inventory-summary` 现另返回 `companies=[{id,code,name,status}]`，包含没有仓库／库存及已停用公司。目录随同一快照持久化，各页固定，范围和内容签名包含公司目录。迁移 `warehouse_procurement.0004_procurementinventorysnapshot_companies` 只增加快照字段并使旧读取缓存失效；采购仅在页面按公司筛选，计算仍读取全公司。见 [公司切换验收](../../procurement-management/docs/stock-company-switch-acceptance.md)。

物料汇总行的 `safetyQuantity` 读取全局物料档案 `safety_stock`，为六位小数的非负十进制字符串；无库存物料同样返回，未匹配编码不返回阈值。该值随物料行保存于同一分页快照并计入内容签名，不复制到各仓库明细、不按公司求和。采购据此展示安全值并计算缺口和备库建议，采购端只读。该字段不改变可分配库存的计算，不从库存中额外扣减安全量。

提供 `/api/internal/warehouse-management/v1/procurement/` 下的 `bindings`、`inventory`、`receipts`、`issues`、`returns` 五个服务鉴权 GET 接口，默认每页 200、上限 500，范围必须是有效账套/公司及允许仓库。前端用户 Cookie 无法调用。

预留使用同前缀的 `GET reservations` 及 `GET/POST reservations/commands`。这些精确路径由接口内的 `authorize` 转交 Auth 校验内部服务凭据，不走用户登录 Token 校验；普通业务 API 仍要求用户登录。2026-11-10 补齐了预留路径登记，修复服务请求被提前返回 `401 MISSING_AUTH_TOKEN`、采购命令持续等待恢复的问题。

2026-11-12：预留 owner 响应新增 `productionConsumptions=[{taskId,feedingLineId,consumedQuantity}]`。两个 ID 分别取采购车间任务来源 ID 和采购投料行来源 ID，实领量按真实领料绑定汇总为六位小数文本，包含同一 owner 的历史预留及多仓多批次；备货和预留本身不计入，取消未领关联不抹去已领历史。原 owner 的总 `consumedQuantity` 等字段兼容保留；采购据此按本任务实领限制分批报工，不能直接使用 owner 总量。字段及两端隔离验证见 [报工与实际领料](../../procurement-management/docs/production-feeding.md#报工按实际领料限制)。本次仅扩展已有事实投影，没有修改库存记账流程或数据库模型。

`tests/test_reservation_auth.py` 通过完整中间件和 URL 链验证服务预留、查询、确认及幂等；同时覆盖缺少服务凭据、错误调用方、用户 Cookie、Auth 拒绝／不可用和公司越权。SQLite 相关 27 项及隔离 PostgreSQL 预留、取消、历史切换和并发相关 30 项均通过。开发环境原阻塞命令已按原操作 ID 自动补偿结束，临时预留释放且未发生实际领用；未直接删锁或新建替代请求。

接口、版本、数量口径、历史映射及运行命令统一记录在 [采购侧接口文档](../../procurement-management/docs/warehouse-read-api.md)。接口只读业务数据；新增迁移 `warehouse_procurement.0002_procurement_read_api` 仅保存版本和读取快照元数据。

真实收货事件产生的回传仍为 `pending`；读取生成的同源版本为 `exported`，不会被回传 worker 发送，也不会阻塞后续回传。拉取和回传共用版本及 payload，防止重复累计。

全公司库存升级已应用开发库迁移、完成真实服务只读联调；未部署，未导入模拟验收业务数据或执行人工历史映射。
