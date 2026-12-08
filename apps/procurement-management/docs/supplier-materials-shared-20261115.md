# 供应商供货物料与参考价共享

> 代码发布状态：已于 2026-11-16 配套正式发布，见[上线核验及业务维护边界](deployment-all-pending-20261116.md)。以下保留开发/预览阶段记录；负责人设置及供应商物料生产批次导入分别按发布记录办理。

状态：实现与隔离验证完成，统一前端预览待确认；未发布、未向生产导入。本次以 2026-11-15 已发布的供应商往来共享为基础。

追加迈杰文件后，首次物料生产导入改用双文件合并批次：5,516 条来源整理为 3,702 组，1,494 组精确关联、2,208 组待关联，45 组价格待确认；已完成合并批次隔离验收。下文 1,816 组及测试数量保留为最初优学单文件验收记录，不再单独执行其生产导入。最新标准清单、生产已导入的迈杰供应商/历史和发布边界见[迈杰供应商及采购历史导入](maijie-supplier-import-20261115.md)。

## 业务规则

桌面入口“供应商往来 → 供货关系”维护全部账套共用的物料范围和人民币含税参考价，单价保留四位小数，零价有效。普通供货与委外加工仍分别维护，首选规则不变，价格不决定供应商。手机保持现有入口和布局。

正式物料按编码、单位精确匹配；无法匹配的关系保存来源名称、规格、编码和单位，标记“待关联”，不创建虚拟物料。待关联、停用关系和停用物料均不参与推荐。待关联项可人工选择相同单位的启用正式物料；已有同供应商、物料、类型关系时返回 409，不覆盖资料，已关联项不能直接更换物料。

导入参考价从第一张表的实际采购日期取最新一日的含税单价，同日不同价则留空并标记“待确认”。新制单按“共享参考价 → 当前账套实际历史采购价”取价并显示来源；人工输入（含零）、主动清空和已保存单据保留原值。实际下单仅补充供货关系，不改写参考价。参考价人工修改后来源改为“人工维护”，单独维护备注或物料关联不改变原价格来源。

管理员、采购主管、采购人员均可办理关系维护，服务端逐次验证有效身份；代理按被代理人权限计算。批次导入、撤销仅限真实应用管理员。沿用操作 ID、行版本、锁顺序和审计，不新增业务授权。

## 数据整理

源文件 `program_resource/优学2026年采购订单.xls`，SHA-256 为 `c7b9f6beafb01738a6b55ec174a03134720be67a8208faa20423bf0ae0fa5e89`。

| 项目 | 数量 |
| --- | ---: |
| 第二张表有效来源行 | 2,606 |
| 供应商 | 309 |
| 供应商＋编码＋单位＋普通供货关系 | 1,816 |
| 精确关联正式物料 | 769 |
| 待人工关联 | 1,047 |
| 可确定参考价 | 1,804 |
| 最新同日不同价格、待确认 | 12 |
| 有效零参考价（包含在可定价中） | 24 |

去掉合计行、补齐省略的供应商，从第一张表补齐单位和逐行价格依据；本次不设首选。第一张表有 1,820 个供应商编码组合，本次以第二张表的 1,816 组为准，不额外创建另外四组。

整理、快照、测试和映射保存于新盘 `backups/apps/procurement-management/supplier-materials-20261115-100701/`：

- `prepared-final/`：原 XLS、标准 JSON、1,816 行整理 CSV、2,606 行完整来源对照 CSV；JSON 与首次审阅版本逐字节一致。
- `evidence/`：逐组供应商 UUID／内部编码／正式物料 UUID 映射 JSON 与 CSV、演练结果。
- `production-before.dump`、`source-before.tar.gz`、`source-hashes-before.json`、`running-images-before.txt`：任务开始时完整数据库、App 源码及运行镜像基线；正式发布前须重新备份，不能直接把本次旧备份作为发布现场基线。

## 模型与 API

迁移 `0077_shared_supplier_materials` 依赖 `0076`，保留既有供货关系与首选约束。`SupplierSupply.item` 可空，新增来源快照、参考价、价格日期、价格来源、冲突标记及批次 UUID。新增来源键条件唯一、待关联身份必填、待关联不得首选、单价非负和无价不得留日期约束。存在新功能数据时拒绝反向迁移，防止丢失来源及价格；发布回退保留新增列和数据。

统一前缀 `/api/procurement-management/`：

| 接口 | 新增契约 |
| --- | --- |
| `GET supplier-relations/supplies` | `association=linked\|pending`；`source=import`；返回 `capabilities.sharedSupplyReferencePrices=1` |
| `GET supplier-relations/supplies/{id}` | 沿用 `item` 包装，返回来源身份和完整原表行、采购价格依据 |
| `GET supplier-relations/supply-items` | 可选 `unit` 精确筛选，仅列启用物料 |
| `POST supplier-relations/supplies` | 可选 `referencePrice`（非负、四位小数、可空）、`referencePriceDate`（可空）；人工新增仍要求正式 `itemIds` |
| `PATCH supplier-relations/supplies/{id}` | 上述价格字段及待关联 `itemId`；保留 `operationId`、`expectedVersion` |
| `POST supplier-relations/supplies/resolve` | 保留 `unitPrice`，增加 `priceSource=shared_reference\|ledger_history\|空`、`referencePriceDate`、`referenceCurrency=CNY` |

关系返回 `association`、`sourceIdentity`（详情）、`referencePrice`、`referencePriceDate`、`referencePriceSource=import\|manual\|空`、`referencePriceStatus=available\|conflict\|empty`、`importBatchId`、`sourceFileName`。价格用十进制字符串或 `null`，不能用真假值判断零价。无参考价时账套历史价仍可回退；历史指真实 `ordered` 采购，不把原 Excel 导入历史伪装成实际下单。

统一前端预览连接当前生产 API。旧后端未声明能力时保留既有维护，禁用参考价和物料关联写入，不发送新增字段、不请求新详情接口；能力消失后有新字段草稿则阻止保存并保留草稿。因此预览中尚无导入的 1,816 组资料，完整界面与权限已通过隔离 API 验证。

## 导入与撤销

离线整理命令只读 Excel，不访问业务库；输出必须位于指定 XFS 新盘：

```bash
.local/venvs/product-archive-versions/bin/python \
  apps/procurement-management/backend/scripts/prepare_supplier_materials.py \
  program_resource/优学2026年采购订单.xls --output-dir backups/apps/procurement-management/新的整理目录
```

正式配套版本发布后，在采购后端生产环境执行管理命令。先只读预检并保存返回的最新映射及 `projectionDigest`：

```bash
python manage.py import_supplier_materials \
  --manifest /维护挂载/supplier-materials.json \
  --actor-user-id 022828331918845033 --actor-name 朱旺
```

核对映射及最新生产数量后，追加 `--apply --expected-projection <本次生产预检摘要>`。命令重新读取 Auth，验证朱旺的真实身份和现有采购管理员权限，审计批次备注“系统维护”。隔离演练摘要不得用于生产执行。固定文件摘要派生批次和逐行 UUID；同一批次重跑返回原结果，不覆盖人工维护。供应商重名、来源关系冲突、单价依据不一致或预检基线变化时整批拒绝；关系、批次命令及审计在一个事务内提交，逐行验证价格和关联数量。没有新增订单、付款、发票、库存或重复历史导入。

提交前失败自动回滚。提交后撤销：

```bash
python manage.py import_supplier_materials \
  --actor-user-id 022828331918845033 --actor-name 朱旺 \
  --undo-batch <批次UUID> --apply
```

仅删除批次内未被后续维护、无实际采购引用的关系。已关联与待关联来源均检查真实采购引用；不删除供应商、账套或业务单据。撤销记录保留审计、保留原因和缺失 ID，重复撤销幂等，已撤销批次不能再次导入恢复。

## 验证与交付

- 隔离 PostgreSQL 从空库完成全部迁移到 `0077`；生产业务克隆成功升级，Django check 和遗漏迁移检查通过。
- 66 项相关后端测试通过：共享与账套回退、零价、审批三级角色及代理、撤权、精确关联、版本冲突、服务独立校验、行锁并发、重复导入、事务失败和安全撤销。
- 全量演练导入 1,816 组，核对 2,606 来源行、769／1,047 关联、1,804／12 定价及 24 零价；重复执行、冲突拒绝、失败回滚及后续维护保护通过，122 张其他表指纹未变。演练结束全部写入回滚，供货关系和批次命令均为 0。
- 前端 353 项单元测试和构建通过；4 项共享物料专项、6 项原供货关系回归及 1 项成品／BOM／委外制单回归通过，共 11 项浏览器测试。覆盖共享零价、账套历史价来源、人工价格保护、来源查看、关联、409 草稿保护、旧后端保护及手机入口。既有制单测试夹具显式标记自制产品，按当前 BOM 的外购与生产原料范围验证，并更新共享选框定位；没有更改业务规则。
- 截图已人工检查，位于 `docs/evidence/supplier-materials/`，包含 1440、1024 桌面与 390 手机，以及来源抽屉；选框沿用共享样式，修正表单宽高对选框的干扰。后端、前端及演练日志保存在上述新盘任务目录。
- 收尾只读核对生产：309 家供应商、309 个共享合作档案、2,144 条有效历史记录，总额 14,861,935.05 元，供货关系及实际采购行均为 0；生产前后端和两个 worker 均健康，镜像仍为 `sync-warning-release-20261115-173319`，迁移停留在 `0074`。统一预览服务正常，公网未登录访问返回 401；未伪造正式会话或写生产测试数据。

统一预览：<https://oa.hzmaijie.com:4433/__preview/start?app=procurement-management>。

用户确认预览后，才合并采购 App 全部待发布改动并正式发布；现场重新核实 `findmnt -T backups` 对应 `/dev/sda`、XFS UUID `b6a8a116-d267-4755-b300-758729d7750b`，备份数据库、权限、源码、配置、前后端及两个 worker 镜像。沿用平台流程隔离构建、配套发布，迁移完成后验证健康、能力字段、登录和授权边界，再重新预检、导入及核对。共享服务沿用线上镜像，不带其他 App 改动。

验证失败恢复采购配套镜像；保留新增结构、数据卷和后续业务，不用旧全库覆盖上线后真实数据。需撤销本次导入时先用批次命令，再核对保留项和授权。

## 未完成、风险与技术债务

待用户预览确认、正式配套发布、现场权限核实和生产导入。本次没有新增技术债务或临时妥协。1,047 组待关联及 12 组价格待确认属于明确业务状态，保留来源供管理员后续整理；生产物料或供应商在发布前变化时必须重新核对映射，禁止模糊关联。优先完成发布前现场复核，再按业务需要维护关联和冲突价格。
