# V2.3 原型开发数据

2026-10-26 已将原型样例显式导入本机采购开发 PostgreSQL。正常入口仍读取真实采购 API；刷新页面即可看到数据。BOM 主数据改由产品档案提供，采购样例导入不再写入本地 BOM 定义、版本或明细表。

## 数据来源与覆盖

数据直接从根目录 `迈杰采购订单管理系统-V2.3.html` 的外层页面及内嵌执行页提取，未手写替代名称、随机数量或演示订单。原文件 SHA256：

```text
1212900319ef56e541bc7c35f71a1182c9b414543030744845238f36413882ad
```

固定计算参考时间为 `2026-10-23T04:00:00Z`，保留原型已有的名称、单号、数量、单位、交期、说明及历史状态。页面中的“今天”、延期天数等实时计算仍使用实际日期。

| 已写入的业务表 | 数量 |
| --- | ---: |
| 账套 | 6 |
| 产品系列 / 产品目录 / 编码与单位组合 | 25 / 81 / 286 |
| 供应商 / 供应商账套档案 | 25 / 19 |
| 采购任务 / 来源需求单 | 62 / 62 |
| 任务产品 / 来源需求明细 / 数量关联 | 142 / 142 / 142 |
| 接单审批快照 / 产品采购分工 | 62 / 139 |
| 产品档案 BOM | 外部只读；采购样例仅保留用于匹配的本地物料主数据 |
| 库存快照 / 备库参数 | 86 / 4 |
| 采购计划 / 采购行 / 到货跟进 / 仓库反馈 | 各 8 |
| 退货申请 | 1 |

62 张任务由执行页 47 张订单（101 条产品）和来源池 15 张需求（41 条明细）组成，来源池数据不混入销售执行进度表。库存与备库展示原型的 4 项库存；其余 82 条是来源池材料库存的两个账套快照，供拆料合并库存使用。物品按编码与单位去重；交易行仍保留其原始名称、规格和单位。

原型执行页中的 BOM 仅作为历史快照和字段匹配参考。标准 BOM 的权威模拟数据由产品档案内置的
`product-archive-v23-prototype-v1` 数据集提供，采购拆料通过 `Item.code = 产品档案.kingdeeCode`
找到产品，再通过 `materialCode + unit` 匹配本地物料；历史拆料由 `BomRun` 和 `BomRunLine` 保存产品档案
revision、层级路径和不可变来源快照。产品档案没有 BOM、物料无法匹配或缓存过期时，预览显示阻断问题并禁止确认。

产品档案数据需先显式预览并应用：

```bash
python manage.py seed_product_archive_v23
python manage.py seed_product_archive_v23 --apply
python manage.py sync_product_archive_materials --full
```

该批次包含 3 个产品、63 个物料和 1 个 68 节点 BOM；另外 2 个产品返回 BOM 待维护。采购不会在运行时读取产品档案或原型源文件，也不会向产品档案数据库写入 BOM。

## 原始快照与模型边界

- 原型缺少部分单据日期和接收时间。数据库必填字段使用固定参考日期，并在 `DemandDocument.source_snapshot.mapping` 标记补位；展示快照保留原始空值，不将补位日期显示为原始单据日期。
- 原型计划中的“示例任务-1”等不对应真实执行任务。保留原任务名称与原关联快照，不创建虚构任务或采购分配。
- 原型未提供样例采购合同的实际版本、审批凭据和下单时间，不补造合同审批链。采购计划、到货数量、检验结果、跟进和退货申请按原型导入。
- 原型人员使用 `prototype:` 命名空间的模拟标识，姓名保存在业务快照及分工名称中。账套主体使用 `prototype:subject:` 标识。未创建 Auth 账号、正式公司主体或真实业务岗位授权；测试新的真实办理流程时，需要在表单中选择实际人员，并将样例账套显式对应到真实主体。
- 尚无业务模型的排单、结算等数据保留在 `ImportedSnapshot(kind="prototype-seed")` 的完整原型归档中；不会因此新增这些模块的办理接口。页面仍遵守现有联调边界。
- 未编辑的样例由 API 显式返回 `prototypeView`，保留进度字段、节点完成率和历史可见状态。修改任务/来源版本或新增采购分配、生产及仓库事实后，停止套用对应任务的历史展示快照；采购修改、跟进、退货及新仓库版本也会使历史采购展示失效。真实数据不回退到前端内置样例。财务岗位不接收任务原始定制快照。

## 重新提取

```bash
node apps/procurement-management/frontend/scripts/extract-prototype.mjs --backend
```

需要前端依赖和 Chromium。输出到 `backend/procurement_management_api/prototype_seed/data/v2_3.json`，不改写既有前端样例、配置或合同图片。连续提取两次验证文件摘要一致。当前导入批次内容签名为：

```text
59c2659f2c88fce826b082b5981e15229269c1cffd812d2210884e40ae0edd08
```

## 导入开发库

命令只允许 `DEBUG=True`，不接入启动脚本。默认执行完整导入后回滚，包括 PostgreSQL 延迟外键检查；`--apply` 才持久化。

```bash
docker exec \
  -e RUN_MIGRATIONS=0 -e RUN_SYNCDB=0 \
  -e COLLECT_STATIC=0 -e WAIT_FOR_DB=0 \
  mj_procurement_management_backend \
  /entrypoint.sh python manage.py seed_procurement_prototype
```

末尾追加 `--apply` 应用。首次使用前按标准迁移流程应用 `0005`。

导入使用确定性 UUID、事务与批次锁。已有同账套单号、物品编码/单位等冲突时，整批回滚；相同批次重复执行返回 `replayed: true`，保留用户后续编辑。内容不同或已导入记录缺失时拒绝继续，不删除、覆盖或自动补建记录。

## 验证

- 后端 SQLite：99 项，87 通过，12 项 PostgreSQL 专用测试跳过。
- 隔离 PostgreSQL：99 项全部通过；包括 10 项新增导入测试，覆盖整批字段/关联、精度、默认回滚、迟发错误回滚、冲突、重放、保留编辑、禁止生产导入及历史展示失效。容器测试需设置 `DJANGO_ALLOWED_HOSTS='*'`，以覆盖既有公共域名测试。
- 前端原有真实 Django 集成：8 项通过；新增原型数据集成：3 项通过，逐一对照 101 条产品的原始进度字段和节点比例，核对采购与库存、浏览器直达、刷新及 1440/390 宽度。
- 前端单元测试、生产构建、迁移漂移检查及平台清单检查通过；构建仍有原有的大包提示，平台检查跳过 Secret。
- 本机开发库已执行预览、应用、重复应用；重复执行无新增记录。18081 实际登录、原型单号/客户/采购计划、来源详情、刷新、权限页、1440/1024/390 布局与 31 秒无循环重载检查通过。

原型数据验收命令：

```bash
PROCUREMENT_TEST_PYTHON="$PWD/.local/venvs/procurement-management/bin/python" \
  npm --prefix apps/procurement-management/frontend run test:integration
PROCUREMENT_EXPECT_PROTOTYPE=1 \
  npm --prefix apps/procurement-management/frontend run test:live
```

## 车间与装配补充批次

基础样例导入后执行 `python manage.py seed_procurement_workshops` 完整预览并回滚；加 `--apply` 才写入当前 DEBUG 开发库。该命令不改写基础批次，独立保存来源签名、稳定 ID 与新增记录清单，重复执行不覆盖修改；已有人工车间配置时整批拒绝覆盖。

补充来源为 `prototype_seed/data/v2_3_workshops.json`，用 `node frontend/scripts/extract-workshop-prototype.mjs` 从原始 HTML 的最终运行行为重提取。包含原型默认人数/每日工时/续作/资源名称、装配产品与拆分来源，以及最终看板 10 条历史可见行；基础原型文件和原始样例 JSON 保持原样。设备单位产能没有来源值，初始化为停用状态，须由管理员核对产能后启用，不能把估算值冒充原始生产能力。

历史行只读显示，缺少的报工、工序累计、预约和交接量显示未知，不创建虚假的生产来源单、分流或过程记录。新建任务通过真实生产草稿下达或装配单下发；同产品出现本地执行后，不再显示其历史车间快照。
