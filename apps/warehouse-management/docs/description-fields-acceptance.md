# 扩展业务字段精简验收

验收日期：2026-11-02。范围为其他入库、其他出库和调拨的单笔、批量及通用操作弹窗。字段规则见[单据字段目录](document-fields.md#手工表单可录入的扩展字段)，财务截图依据见 [Excel 字段矩阵](excel-fields/matrix.md)。

## 实现与边界

- [`editableDescriptionFields`](../frontend/src/data/finance/descriptions.js) 独立维护三类表单的可录入字段及顺序；完整快照注册与 `descriptionPayload` 序列化保持独立。
- [`FinanceDescriptionFields`](../frontend/src/components/movements/FinanceDescriptionFields.vue) 要求调用方指定业务类型，支持排除基本信息已有字段，无适用字段时隐藏区块。
- 所有扩展字段组件调用方均已接入规则。移除源单类型、入出库类型、摘要及对应业务不适用的手填入口，保留 API、数据库和来源／历史快照字段。
- 批量其他出库的领料人在各单据基本信息中保留一次；批量预填后可逐单修改。调拨不展示领料人，也不通过批量预填写入该项。
- 单据备注与明细备注独立，负责人和业务员独立；扩展字段不新增必填要求，辅助计量和计划价格不换算基本数量、不参与库存成本计算。

本阶段不修改后端接口或数据库结构，也未执行历史数据清理。后续经明确授权的详情类型筛选、去重及本地开发库描述值清理，单独记录在[快照精简验收](snapshot-fields-acceptance.md)，不改变本页原有执行结果。未提交或部署，工作树中的其他业务改动予以保留。

## 入口与实测结果

以下浏览器验证均通过本地 Gateway、真实登录、真实 API 和 PostgreSQL 执行。使用明确标记为 `warehouse-acceptance:e2e:description-fields:AC-DESC-*` 的独立验收公司、物料、仓库及单据；只追加验收数据。未使用强制点击或直接修改组件状态。

| 原型／页面入口 | 启用条件 | 实际结果 | 截图证据 |
| --- | --- | --- | --- |
| 入库 → 其他入库 | 具体公司，物料及位置有效 | 单据级 4 项、每行 5 项，与规则完全一致；两行备注分别保存，刷新后保持 | [1440×960](evidence/description-fields/single-inbound-1440.png)、[1024×768](evidence/description-fields/single-inbound-1024.png) |
| 出库 → 其他出库 | 具体公司，存在可选库存 | 单据级 5 项、每行 4 项；用途仅在此类表单保留，两行备注分别保存 | [1440×960](evidence/description-fields/single-outbound-1440.png)、[1024×768](evidence/description-fields/single-outbound-1024.png) |
| 入库 → 批量创建其他入库 | 具体公司，批量类型为其他 | 与单笔相同；修改扩展字段后取消本单核对状态；放弃草稿不发送业务 POST | [1440×960](evidence/description-fields/batch-inbound-1440.png)、[1024×768](evidence/description-fields/batch-inbound-1024.png) |
| 出库 → 其他出库 → 批量创建 | 具体公司 | 每单扩展区排除领料人，基本信息仅一个输入；批量赋值后第一单可独立改写，第二单保持预填值 | [1440×960](evidence/description-fields/batch-outbound-1440.png)、[1024×768](evidence/description-fields/batch-outbound-1024.png) |
| 盘点与调拨 → 调拨任务 → 发起调拨 | 具体公司，有可调库存 | 单据级 4 项、明细级 7 项；不显示领料人、工程项目、成本对象或产品信息 | [1440×960](evidence/description-fields/single-transfer-1440.png)、[1024×768](evidence/description-fields/single-transfer-1024.png) |
| 出库 → 调拨单 → 批量创建调拨 | 具体公司 | 字段与单笔调拨相同，无领料人及其批量预填入口；键盘关闭保留放弃确认 | [1440×960](evidence/description-fields/batch-transfer-1440.png)、[1024×768](evidence/description-fields/batch-transfer-1024.png) |

通用操作弹窗及明细组件通过同一字段选择规则接入，并通过完整前端测试和构建检查；上述截图取自实际页面的常用入口。

## 数据与交互验证

| 检查项 | 结果与证据范围 |
| --- | --- |
| 字段集合、顺序与排除项 | 新增 10 项前端测试覆盖三类表单的头／行字段、排除项、未知类型和空集合；浏览器逐项比较实际输入字段及顺序 |
| 序列化兼容 | 完整注册和序列化仍保留来源类型、摘要、产品等历史字段；表单显隐不裁剪 API 快照契约。现有字段映射测试随完整前端测试通过 |
| 十进制与成本边界 | 测试覆盖六位小数数量与辅助数量、四位计划单价、金额字符串传输及独立库存成本；浏览器保存 `0.000001` 数量和 `3.4567` 计划单价，刷新后核对 |
| 备注与负责人 | 浏览器保存并读取单据备注及两条不同明细备注；前端测试验证负责人、业务员和备注映射互不覆盖 |
| 失败保留草稿 | 1440 入库场景仅对首次提交注入业务错误，验证原备注及各行字段保留，随后解除拦截，通过真实 API 保存 |
| 批量重新核对及领料人 | 修改批量其他入库扩展字段使核对失效；两单其他出库各只有一个领料人，预填后可独立覆盖；取消批量表单无业务 POST |
| 草稿和库存 | 单笔保存后返回的 `stockPosted` 为 `false`；本轮不对新建入出库草稿执行审核、上架或出库。初始化库存仅写入新建验收公司 |
| CSV | 入出库实际记录均下载当前结果，验证 UTF-8 BOM 和真实单号；现有 CSV／快照字段映射测试通过 |
| 打印 | 入出库详情打开预览，核对真实备注和模板就绪；关闭预览后 `printCount` 不变。[入库1440](evidence/description-fields/print-inbound-1440.png)、[入库1024](evidence/description-fields/print-inbound-1024.png)、[出库1440](evidence/description-fields/print-outbound-1440.png)、[出库1024](evidence/description-fields/print-outbound-1024.png) |
| 公司只读 | 复用作业工具栏回归，验证全部公司下新建盘点、发起调拨、批量办理调拨均禁用；公司权限相关前端测试通过 |
| 两种尺寸与键盘 | 1440×960、1024×768 均使用实际点击，Enter 展开扩展区，Escape 触发未保存确认，可继续编辑或确认放弃；检查弹窗内部及整页无横向溢出 |

## 执行记录

前端目录执行：

```sh
npm test
npm run build
PLAYWRIGHT_HTML_OPEN=never PLAYWRIGHT_HTML_OUTPUT_DIR=../.runtime/description-fields-browser-report npx --no-install playwright test tests/browser/description-fields.spec.js tests/browser/operations.spec.js --grep 'description fields|operations toolbar separates' --reporter=line,html
```

平台根目录执行：

```sh
python3 scripts/appctl.py check --skip-secrets
git diff --check -- apps/warehouse-management
```

| 检查 | 最终结果 |
| --- | --- |
| 完整前端测试 | **314 通过，0 失败，0 跳过**，包含新增的 10 项扩展字段测试 |
| 前端构建 | 通过；保留现有 xlsx 分块略大于 500 kB 的提示 |
| 相关浏览器回归 | **8 通过，0 失败，0 重试**，49.1 秒；6 项新表单场景及 2 项现有作业／全部公司只读场景 |
| `appctl.py check --skip-secrets` | 通过，21 个 App manifest 验证成功 |
| 仓储范围 `git diff --check` | 通过，无空白错误 |

测试代码：[字段规则与序列化](../frontend/tests/finance-description-fields.test.js)、[表单浏览器回归](../frontend/tests/browser/description-fields.spec.js)、[作业工具栏回归](../frontend/tests/browser/operations.spec.js)。本地完整测试日志为 `.runtime/description-fields-unit.log`，构建日志为 `.runtime/description-fields-build.log`，浏览器报告为 `.runtime/description-fields-browser-report/index.html`；这些路径相对于仓储 App 根目录，属于本地产物。

## 未验证范围

本轮运行上述相关浏览器套件，未宣称仓储全部浏览器用例完成。普通用户的完整身份／权限端到端矩阵、批量业务实际记账全流程未在本轮重复运行；本任务未修改这些业务处理或服务端权限。打印仅验证浏览器预览及预览不计次，实体打印机、系统打印对话框及纸张输出未验证。
