# 流程节点订单数量显示修复

> 已于2026-12-03 12:54:57（北京时间）随 `all-pending-20261203-041542` 配套正式发布。下方开发阶段记录保留，正式状态以[本次上线记录](deployment-all-pending-20261203-041542.md)为准。

2026-12-03 修复桌面流程节点的“订单数量”显示为 `—`。问题由本次统一小数显示改动引入：后端既有 `quantity` 是 `31.000000 套`，前端将包含单位的字符串传入纯十进制格式化函数，因校验失败显示空值。

前端改用接口已有的 `quantityValue`，兼容读取 `product.quantity`，按原始十进制字符串格式化后拼接 `product.unit`。例如 `31.000000` 显示 `31 套`、`12.340000` 显示 `12.34 台`、零显示 `0 件`。微量和大数保留有效精度，缺失或无效值继续显示 `—`，单位缺失沿用原接口的“件”。不解析带单位文本，不转换浮点数。

截图后续指出“节点-接单审批操作 → 来源任务单信息”的数量仍为 `31.000000 套`、`1.000000 台`。该位置使用独立的 `TaskFlowIntake`，此前直接拼接原始数量与单位，没有调用数量格式化。现已补齐该组件、`TaskSourceSheet` 来源详情和 `TaskDetailDrawer` 的来源数量展示，统一使用现有 `formatDecimal`，整数显示 `31 套`、`1 台`，小数去掉无效尾零，缺失和无效数量显示 `—`。来源详情通过单元格插槽格式化，原始数值继续用于范围筛选；旧详情仍保留独立的 `quantityValue`。

本次只调整列表及来源数量展示，后端接口、数据库、来源、筛选、导出和金额精度沿用现状，未修改生产数据。保留工作树其他改动。

## 验证

- 新增真实 Vue 工作区浏览器回归，隔离业务提供器返回与正式 `workflow_row/workflow_display` 一致的结构，包含带单位的展示字段和独立原值。修复前断言实测得到 `—`，无法通过 `31 套` 的断言；修复后通过。
- 768、1024、1440px 三个浏览器场景通过；每种宽度核对全部 13 个流程页签、负责人及产品分组，覆盖整数、小数、字符串零、数字零、六位微量、大数、旧响应缺少 `quantityValue`、缺单位、缺数量、无效数量共 10 种情况。刷新后采用新原值，不读过期展示文本，页面无横向溢出和脚本错误。
- 463 项前端单元测试通过。隔离源码显式指定 `server.env.docker` 的统一构建通过，`git diff --check` 通过。
- [验证摘要](evidence/workflow-quantity-20261203/validation.json)、[修复前回归](evidence/workflow-quantity-20261203/before.log)、[修复后回归](evidence/workflow-quantity-20261203/after.log)。截图：[768px](evidence/workflow-quantity-20261203/workflow-quantity-768.png)、[1024px](evidence/workflow-quantity-20261203/workflow-quantity-1024.png)、[1440px](evidence/workflow-quantity-20261203/workflow-quantity-1440.png)。
- 来源补充回归：3 个宽度场景全部通过，各自验证接单审批来源表和来源详情表、普通产品与直接采购两种布局、10 类原始数量、原始数据不变、数量范围筛选、刷新后的新数量；直接采购参考价仍显示 `313.920000`。去掉本次来源修复的隔离源码在 `31.000000 套` 与 `31 套` 的断言失败，确认用例能够捕获遗漏。证据：[来源回归](evidence/workflow-quantity-20261203/source-browser.log)、[来源修复前](evidence/workflow-quantity-20261203/source-before.log)、[单元](evidence/workflow-quantity-20261203/source-unit.log)、[构建](evidence/workflow-quantity-20261203/source-build.log)，截图：[768px](evidence/workflow-quantity-20261203/source-quantity-768.png)、[1024px](evidence/workflow-quantity-20261203/source-quantity-1024.png)、[1440px](evidence/workflow-quantity-20261203/source-quantity-1440.png)。
- 扩展旧 `range-filters.browser.test.mjs` 的日期范围用例仍在 `.pm-task-workspace` 启动前超时，未执行到来源表断言。去掉本次来源修复的隔离源码同样失败，沿用既有 `PM-TEST-003`（默认 `{}` 启动响应缺少现行启动资料）跟进，本轮不声称该旧套件通过。新来源专项直接挂载实际 Vue 组件并验证原值筛选成功。保留[本轮失败](evidence/workflow-quantity-20261203/source-range.log)与[修改前基线](evidence/workflow-quantity-20261203/source-range-baseline.log)。

## 预览与发布

[统一前端预览](https://oa.hzmaijie.com:4433/__preview/start?app=procurement-management) 按现有机制读取当前工作区前端，连接正式登录、权限和 API；匿名访问入口返回 401。完整显示回归使用隔离响应，未在正式业务页面写入测试数据。

本次交付待预览确认，未切换正式前端，无后端或数据库上线步骤；正式页面当前仍是 `all-pending-20261203-090152`。无新增技术债务或临时妥协方案，剩余工作为确认后正式发布前端。
