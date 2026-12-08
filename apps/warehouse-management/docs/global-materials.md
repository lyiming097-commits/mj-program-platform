# 全局物料档案

物料基础信息、目录关系、单位、安全库存、最低及最高库存全局维护。库存和来源单据继续归属具体公司。合并只迁移物料引用，不重新记账，不移动货物，不覆盖历史单据的名称、规格或单位快照。

## 配置与接口

| 对象 | 接口 | 规则 |
| --- | --- | --- |
| 全局物料 | `master-data/materials` | 管理员在全部公司或具体公司维护；输入、输出无 `companyId`、`defaultWarehouseId` |
| 全局目录 | `master-data/material-tree` | 共享目录；禁止自引用和循环 |
| 公司默认仓库 | `master-data/material-company-profiles` | 必须明确 `companyId`；公司和物料创建后不可更换 |
| 公司库存批次 | `InventoryLot` 内部模型 | 按公司、物料、批次号唯一，无新增批次 CRUD 路由 |
| 库存与流水 | 既有库存接口 | 从仓库确定公司；物料共享不转移库存 |

公司物料配置载荷为 `companyId`、`materialId`、`defaultWarehouseId`。默认仓库可清空为 `null`；非空时必须在用且属于配置公司。更新必须携带 `version`。每家公司每个物料最多一份配置。停用公司历史可读，拒绝修改其默认仓库及业务库存。

设置页物料档案为全局管理项，普通用户保持只读。默认仓库配置仍要求具体公司；全部公司下显示原因。业务表单优先使用该公司的默认仓库，不可用时沿用有效仓库回退及库位校验；默认仓库不是库存实际位置。

安全库存与各公司该物料的可用库存合计比较，避免按单批次误判或跨公司相加掩盖缺货。台账、总览及筛选使用统一派生状态。编辑阈值不生成流水，不改库存数量或业务版本。最低及最高阈值保留既有展示作用，不增加规则引擎或单位换算。

跨公司调拨沿用来源的全局物料 ID。兼容输入 `toMaterialId`，提供时必须等于来源物料。两侧公司、仓库、库位继续分别校验；发出扣来源，接收生成目标公司独立批次并加库存，保留来源成本及收货日期。

物料内置定位码为 `MAT-{物料编码}`；旧 `MAT-{公司编码}-{物料编码}` 和已绑定标签继续识别。全局物料定位保留当前库存公司范围。条码规则和打印登记仍按具体公司维护。物料 CSV 导出全局基础信息，去除物料公司归属及默认仓库列；库存及业务单据 CSV 保留公司。

采购同步及手工来源快照使用全局物料。采购已有同编码档案时校验单位和启用状态，不覆盖用户基础信息。期初导入按全局编码匹配已维护物料；未知物料在预览中报错，不创建/覆盖主档或阈值。库存落入选定公司仓库。

## 迁移与恢复

顺序：`warehouse_master_data.0004_material_company_profiles` → `warehouse_inventory.0005_inventory_lot_company` → `warehouse_master_data.0005_global_material_catalog`。

1. 执行 `manage.py audit_global_material_catalog`，按已应用数据库结构生成只读报告。报告包含重复编码、单位差异、默认仓库、引用数量、主档映射及阻断项。
2. 用 `pg_dump -Fc` 备份并通过 `pg_restore --list` 校验；停止业务写入，归档备份及预检报告。
3. 无阻断项后执行 `manage.py migrate --noinput`。先回填批次公司，再迁移物料引用和默认仓库，最后移除原物料公司及默认仓库字段并建立条件唯一约束。
4. 再执行预检与 `audit_warehouse_companies --applied-schema`。前后 `inventoryFacts` 的库存余额和流水摘要必须相同，余额与流水数量差异必须为零。

同编码优先保留 `mj` 主档，否则按最早创建时间、真实 ID 选择。主档字段及时间保持不变，各公司原默认仓库分别迁入配置。历史空编码不合并，保留各自 ID；纯空白规范为空字符串。新建或修改编码必须非空。不同单位、目录循环、关联不一致或唯一约束冲突阻止整次合并，不猜测修复或换算。历史跨公司调拨两端物料编码不同则报告原行 ID，禁止自动改写。

所有物料外键和条码标签目标 ID 迁向主档；重复档案删除，单据、明细、批次、库存、流水和事件 ID 保持不变。重复目录边只保留一条。迁移事务校验非物料关联的历史事实摘要，PostgreSQL 修改结构前验证延迟外键。身份合并不可逆，恢复必须使用已验证备份。

## 验证记录

2026-11-02 本地开发库已完成三项迁移。迁移前 2,652 条物料存在 60 组重复编码，无单位或关系阻断；归并后为 2,436 条全局物料，原 2,652 份公司默认仓库配置分别保留。移除的 216 条重复档案已将所有物料外键及物料条码目标迁向主档；可从迁移前备份恢复。没有重新记账。

迁移时的 4,435 条余额、6,915 条流水，其非物料引用字段摘要前后完全一致。公司关系错误、余额与流水数量差异均为 0。合并事务还核对其余历史业务表的非物料关联字段，任一变化均中止事务。原预检、迁移日志和完整审计保存在本地忽略目录 `.runtime/global-materials-20261102-pa9Sdx/`；已验证备份为其中的 `warehouse-before-final.dump`。可归档的摘要见 [迁移核对记录](evidence/global-materials/2026-11-02/migration-summary.json)。

迁移测试在独立 PostgreSQL 测试库的临时 schema 中执行真实迁移，覆盖迈杰主档优先、无迈杰记录时保留最早档案、历史空编码、默认仓库、同批次跨公司、历史余额/流水/条码、单位冲突和目录循环。业务测试覆盖全局唯一、管理员权限、公司配置版本与归属、期初导入及分公司阈值。后端测试库为 `test_warehouse_global_materials_final`，运行后自动销毁；没有使用开发库执行单元测试。

| 检查 | 结果 |
| --- | --- |
| PostgreSQL 后端整轮 | [414/414 通过](evidence/global-materials/2026-11-02/backend-tests.txt)，包含真实迁移及并发测试，无跳过 |
| 前端整轮 | [293/293 通过](evidence/global-materials/2026-11-02/frontend-tests.txt)，覆盖全局查询、公司默认仓库适配、扫码及请求载荷 |
| 前端构建 | [通过](evidence/global-materials/2026-11-02/frontend-build.txt)，保留既有 SheetJS 大分块提示 |
| 模型迁移一致性 | [无遗漏模型变化](evidence/global-materials/2026-11-02/model-check.txt) |
| DBML | [62 张表检查通过](evidence/global-materials/2026-11-02/dbml-check.txt) |
| 平台清单 | [21 个 App 检查通过](evidence/global-materials/2026-11-02/appctl-check.txt)，未修改其他 App |
| 浏览器专项及兼容回归 | [20/20 同轮通过](evidence/global-materials/2026-11-02/browser-tests.txt)，覆盖 1440×960、1024×768 的全局档案、公司切换、单笔/批量调拨、设置布局与失败处理 |
| 仓储差异检查 | `git diff --check -- apps/warehouse-management` 通过 |
| 验收数据写入后审计 | [公司关系及余额／流水异常均为 0](evidence/global-materials/2026-11-02/delivery-audit.json) |

浏览器测试通过本地 Gateway、真实 Auth 会话及 API；测试写入仅追加带 `warehouse-acceptance` 标记的数据。迁移前后摘要对比先于浏览器写入完成，后续验收库存不作为迁移差异。实体打印机及纸张输出未测试。

| 入口／条件 | 实际结果与证据 |
| --- | --- |
| 全部公司 → 管理员新增物料 | 不选择所属公司，无主档默认仓库字段；新编码全局唯一，六位小数阈值保持，CSV 带 BOM 且无公司归属列；`global-materials.spec.js` 两尺寸 |
| 具体公司 → 配置物料默认仓库 | 同一物料分别配置两家公司仓库，刷新保留且互不影响；全部公司下配置按钮禁用并解释原因；`global-materials.spec.js` 两尺寸 |
| 库存查询、扫码及期初导入 | 两家公司共享同一物料 ID，库存、批次及位置仍分别归属；全局物料码在汇总范围定位全部对应库存；`companies.spec.js` 及 PostgreSQL 全局物料测试 |
| 跨公司单笔／批量调拨 | 无目标物料选择，保留公司与库位校验、未保存保护、两阶段库存写入；接收沿用同一物料 ID，目标批次、成本、库龄及来源可追溯；`cross-company-transfers.spec.js` 两尺寸 |
| 低库存警告 | 同一全局阈值分别比较公司库存；同公司多批次合计，不跨公司相加；阈值编辑不改库存数量、流水及库存版本；PostgreSQL 全局物料测试 |
| 非管理员维护 | 主档及公司物料配置写入均返回 403；主档及默认仓库维护控件给出管理员限制说明；PostgreSQL 权限测试，未追加真实普通身份浏览器用例 |
| 切换公司／列表刷新失败／配置冲突 | 过期数据不覆盖新范围；真实写入成功但刷新失败给出明确反馈；版本冲突保留表单；`companies.spec.js`、`settings-failures.spec.js` |
| 历史重复物料 | 主档优先级、同批次跨公司、默认仓库及关联 ID 保持；单位冲突／目录循环整笔中止；真实迁移测试及迁移前后审计 |

20 项浏览器回归仅覆盖本次相关的五个套件，没有重跑仓储所有历史浏览器文件。日志中的删除引用保护、409 版本冲突及注入的 400/503 属于预期失败验证。已恢复验收会话原公司偏好，保留所有明确标识的验收业务记录。

| 截图 | 1440×960 | 1024×768 |
| --- | --- | --- |
| 全局物料表单 | [查看](evidence/global-materials/2026-11-02/global-material-form-1440.png) | [查看](evidence/global-materials/2026-11-02/global-material-form-1024.png) |
| 公司 A 默认仓库 | [查看](evidence/global-materials/2026-11-02/company-A-default-1440.png) | [查看](evidence/global-materials/2026-11-02/company-A-default-1024.png) |
| 公司 B 默认仓库 | [查看](evidence/global-materials/2026-11-02/company-B-default-1440.png) | [查看](evidence/global-materials/2026-11-02/company-B-default-1024.png) |
| 同物料跨公司调拨 | [查看](evidence/global-materials/2026-11-02/cross-company-mapping-1440.png) | [查看](evidence/global-materials/2026-11-02/cross-company-mapping-1024.png) |
| 整单接收与独立批次 | [查看](evidence/global-materials/2026-11-02/cross-company-received-1440.png) | [查看](evidence/global-materials/2026-11-02/cross-company-received-1024.png) |
| 批量调拨 | [查看](evidence/global-materials/2026-11-02/cross-company-batch-1440.png) | [查看](evidence/global-materials/2026-11-02/cross-company-batch-1024.png) |

复核命令：

```bash
docker exec -e RUN_MIGRATIONS=0 -e COLLECT_STATIC=0 \
  mj_warehouse_management_backend /entrypoint.sh python manage.py audit_global_material_catalog
docker exec -e RUN_MIGRATIONS=0 -e COLLECT_STATIC=0 \
  mj_warehouse_management_backend /entrypoint.sh python manage.py audit_warehouse_companies --applied-schema
docker exec -e RUN_MIGRATIONS=0 -e COLLECT_STATIC=0 \
  -e WAREHOUSE_TEST_DB_NAME=test_warehouse_global_materials_verify \
  mj_warehouse_management_backend /entrypoint.sh python manage.py test \
  warehouse_management_api.tests --settings=mj_backend.test_settings --noinput
npm --prefix apps/warehouse-management/frontend test
npm --prefix apps/warehouse-management/frontend run build
cd apps/warehouse-management/frontend
npx playwright test tests/browser/global-materials.spec.js tests/browser/cross-company-transfers.spec.js tests/browser/companies.spec.js tests/browser/settings-layout.spec.js tests/browser/settings-failures.spec.js
cd ../../..
git diff --check -- apps/warehouse-management
```
