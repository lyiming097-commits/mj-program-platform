# 采购金额六位精度交付（2026-11-26）

**正式状态：2026-11-26 15:44:17（北京时间）已纳入 `all-pending-20261126-070929` 配套发布。** 详见[正式发布记录](deployment-all-pending-20261126-070929.md)；下文测试和预览描述保留开发时点事实。

本轮完成采购金额及仓储直接承接链路的六位精度开发，现已配套正式发布和迁移，未创建生产测试单据。统一预览保留正式登录、权限和 API：

https://oa.hzmaijie.com:4433/__preview/start?app=procurement-management

预览连接已配套的正式后端，`features.moneyPrecision6` 已启用；对旧后端仍保留配套更新提示。完整写入在隔离 PostgreSQL 验证，不把旧 API 的预览写入当作六位流程验收。其他工作树修改保留，历史库存清理继续暂停。

## 实现与兼容

- 最小金额单位为 `0.000001`。后端 `shared/money.py` 使用 Decimal、64 位运算上下文和 ROUND_HALF_UP；前端 `domain/money.js` 使用 BigInt 百万分之一元，不通过 Number 求和、比较或分摊。
- 接受 `313.9200000000` 等可无损归一的尾随零；拒绝第七位及以后出现非零小数、科学计数、非有限值及容量溢出。金额保留 18 位整数容量，通常单价保留 16 位；金额字符串固定六位。数量、税率、比例、汇率沿用原规则。
- 明细乘积一次舍入，总额累计已确定明细。付款、发票占用、退款、预付及成本分摊采用最大余数法，同余按稳定来源 ID／行序分配。
- 来源明细按**已保存采购行金额**分配，避免历史行舍入后再以数量乘单价生成不同总额；未分配数量保留自己的份额。隔离数据复现两张已下单来源的 `313.9200000000`、`693.9200000000` 报错并验证修复，来源合计与保存金额一致。
- 覆盖单价、参考价、采购／委外、合同、辅费、发票、付款、退款、返还、成本、统计、SQL 聚合及 CSV。金额输入使用文本十进制与六位步长，避免 Vue 隐式转 Number 丢失大额精度。
- 自动大写金额支持角、分、厘、毫、丝、忽。原件、人工保存票面、既有合同 JSON 和审计不改写。旧合同签名只在数值相同时保留原格式，新制／重制按六位冻结；原版本、合同失效及审批保护继续生效。
- 仓储兼容覆盖来源接收、入库、退货和直接库存成本流转。单位成本输入及显示支持六位；每行估值先 HALF_UP 到六位，再累加汇总，SQL 与明细一致。见[仓储配套](../../warehouse-management/docs/money-precision-six-20261126.md)。
- 当前启用的 Excel 为生产数量任务单，没有金额列；其整数／有效小数格式和超过 Excel 精确容量的文本保护保持。现有金额输出为 CSV、合同和付款票面，固定六位。未恢复已移除的采购单打印／PDF 按钮，未新增金额 Excel 功能。

## 字段与增量迁移

采购 40 个字段、28 张表；逐字段原／新类型及迁移号见[字段清单](money-precision-six-fields-20261126.json)。

| 迁移 | 范围 |
| --- | --- |
| `0117_money_precision_six` | 38 个金额／价格字段；金额通常 `(20,2) → (24,6)`，单价 `(20,4) → (22,6)` |
| `0118_money_precision_rate` | 历史计件工资单价扩为 `(22,6)`，不改变比例字段 |
| `0119_invoice_price_precision_capacity` | 发票产品单价原本为六位，补足总位数至 `(22,6)`，保留整数容量 |

仓储 37 个字段、14 张表、4 项迁移，见[仓储清单](../../warehouse-management/docs/money-precision-six-fields-20261126.json)。迁移只扩容，不重算历史金额；产生六位数据后不得降精度回退。

## 隔离验证

| 检查 | 结果与范围 |
| --- | --- |
| 采购后端 | 最终 99 项通过：六位算术、来源金额、历史签名、微额分次付款、幂等、版本冲突、回滚、V3、付款表单及流程对齐；另 88 项采购／合同／物料及结算相关回归通过，两组有重叠，不累加为唯一用例数 |
| 仓储后端 | 52 项通过：来源兼容、六位采购／委外、入库记账／退货、成本继承、零成本及库存估值 |
| 前端单元 | 采购 449 项、仓储 353 项通过；仓储使用 Node 22，系统 Node 20 缺少既有测试要求的标准 API |
| 采购浏览器 | 24 项实际构建产物＋隔离真实 API 通过：768／1024／1440、来源详情、付款审批及财务办理、发票、附件重试、微额、大额及能力保护；另 1 项共享单据画布验证旧四位单价显示六位，没有增加界面入口 |
| 仓储浏览器 | 1 项实际库存成本组件通过：六位预填、尾零、微额、大额、超精度／容量及只读显示，不请求业务 API |
| 迁移与系统 | 两 App Django check、迁移一致性检查通过；隔离 PostgreSQL 验证扩容容量及存量原值不变，见证据中的迁移结果 |
| 构建 | 两 App 均通过隔离源码、显式 `server.env.docker` 的统一构建；采购保留既有 500KB 分块提示 |

证据目录：[evidence/money-precision-six-20261126](evidence/money-precision-six-20261126/)。截图：[付款](evidence/money-precision-six-20261126/money-six-payment.png)、[采购来源](evidence/money-precision-six-20261126/source-purchase-1440.png)。首次列表展示约 998ms，仅代表本次隔离夹具。

迁移补充验证在旧 `0116` 结构下写入隔离采购单、合同、发票、辅费、付款、调整、垫付和退款事实，扩容后比较全部 162 张应用表的逐字段规范化哈希，全部一致；40 个目标字段的总位数与小数位均符合清单。[逐表结果](evidence/money-precision-six-20261126/migration-seeded-result.json)保留各表行数及摘要，不以空表检查替代存量金额验证。仓储对应检查为 75 张表、26 张非空。

统一预览入口和 API 在无登录情况下均返回 401，前端资源返回 200；没有调整预览权限或冒充正式用户登录验收。

扩大检查的 142 项旧生产／下推套件未全绿：仍调用退役本地生产入口、导入已移除模块或缺少当前必填版本。代表失败已在任务开始前源码及独立测试库复现（410、缺模块、409）。保留首次日志，不为通过旧断言恢复退役业务，不计入通过数，沿用 `PM-TEST-003`。

复现入口（仓库根，所有数据库测试必须指向隔离库）：

```bash
npm test --prefix apps/procurement-management/frontend
npm exec --yes --package=node@22 -- node --test apps/warehouse-management/frontend/tests/*.test.js
CHROMIUM_PATH=/home/h3c/.cache/ms-playwright/chromium-1228/chrome-linux64/chrome node --test apps/warehouse-management/frontend/tests/inventory-cost-precision.browser.test.mjs
python3 scripts/frontend-release.py build --app procurement-management --env-file server.env.docker --source-root .codex-artifacts/procurement-money-six-20261126/build-source
python3 scripts/frontend-release.py build --app warehouse-management --env-file server.env.docker --source-root .codex-artifacts/procurement-money-six-20261126/build-source
```

## 正式切换步骤与验收边界

1. 用户确认预览后，重新冻结采购及必要仓储源码，盘点期间新增业务和迁移；其他会话修改不能直接视为本轮已验证。
2. 写备份前核实 `findmnt -T backups` 为指定 `/dev/sda` XFS、UUID `b6a8a116-d267-4755-b300-758729d7750b`。本轮源码基线在 `backups/apps/procurement-management/money-six-20261126-060103/`，正式数据库、附件、配置及镜像须在发布阶段备份。
3. 先应用仓储扩容、兼容后端及必要成本前端，再配套采购扩容、后端和所有同镜像 worker，验证能力及同步后切采购前端。
4. 使用正式授权会话只读核验两张来源单、列表、详情、导出及同步健康。新写入先以隔离数据验收，不在生产创建测试付款。
5. 异常回退代码／配置仍须完整读取六位数据；保留扩容字段，不降精度、不全库覆盖新业务，不启动历史清理。

无新增资金正确性、权限或事务临时妥协。配套发布已完成，P1 剩余为真实授权会话核验；P2 为已证实的旧测试维护及既有大分块优化，见 [TECHNICAL_DEBT.md](../TECHNICAL_DEBT.md)。
