# 不可选择项点击提示验收

验收日期：2026-10-26。范围仅限仓储前端选择反馈，不修改后端、数据库、业务资格或权限。

## 交互

- 不可选择的原生复选框继续禁用。点击复选框所在区域才调用现有仓储 Toast，4.2 秒后自动消失。
- 不增加常驻图标、原因文字或悬停气泡；出入库操作列不再重复展示不可办理原因。选择列宽度保持原值。
- 提示区域支持 Tab、Enter 和 Space，完整原因通过 `aria-label`、`aria-describedby` 和隐藏描述提供。
- 点击提示不勾选、不打开行详情、不写入业务；同一原因重复点击不叠加提示。页面不再重复发起同一 Toast。
- 生产入库的复选框已放入提示组件的实际点击区域，修复原先控件与提示并列、点击不到提示的问题。

## 实际验证

通过本地 Gateway、真实 Auth 和仓储 API，在 1440×960、1024×768 下验证：

| 场景 | 结果 | 用例 |
| --- | --- | --- |
| 全部公司不可选项 | 初始无 Toast；实际点击后提示选择具体公司，自动消失；保持未勾选，无详情和业务请求 | `selection-feedback.spec.js` |
| 全部公司全选 | Enter／Space 可获得提示，不选中记录，不重复叠加 Toast | `selection-feedback.spec.js` |
| 生产物料剩余为零 | 禁用复选框完整位于提示区域；点击及键盘激活说明原因，可选物料仍能勾选、取消 | `selection-feedback.spec.js` |
| 未审批但保留历史的采购来源 | 不常驻原因，点击选择区域显示真实原因；仍然禁止办理；原有历史查看及不合格退货可用 | `source-admission.spec.js` 的 `revoked sources` |
| 全选、半选及批量流程 | 仅选择可办理来源；批量收货、质检、失败重试和刷新持久化继续通过 | `batch-operations.spec.js` 的 `all-source select-all` |
| 布局 | 点击提示不扩大控件宽度，无整页横向溢出 | 上述用例 |

新增生产测试仅对显式 `warehouse-acceptance:e2e:` 来源登记一行待上架记录，以验证额度耗尽；不完成上架。既有批量及退货测试使用其独立验收记录，保留开发库原有业务。

## 命令与结果

- `npm --prefix apps/warehouse-management/frontend test`：211 项通过。
- `npm --prefix apps/warehouse-management/frontend run build`：通过；保留既有大包体积提示。
- `npm --prefix apps/warehouse-management/frontend run test:e2e -- selection-feedback.spec.js source-admission.spec.js --grep 'selection feedback|revoked sources'`：6 项通过。
- `npm --prefix apps/warehouse-management/frontend run test:e2e -- batch-operations.spec.js --grep 'all-source select-all' --output=../.runtime/selection-batch-results --reporter=list`：2 项通过。
- `python3 scripts/appctl.py check --skip-secrets`：21 个 App manifest 通过，按参数跳过 Secret。
- `git diff --check -- apps/warehouse-management`：通过。

截图位于 `.runtime/screenshots/selection-all-{1440,1024}.png` 和 `.runtime/screenshots/selection-production-{1440,1024}.png`；定向 HTML 报告位于 `.runtime/browser-report/`。

本轮完成上述定向回归，未重跑整个浏览器套件和后端测试。其他采购、退货、领料及调拨弹窗继续复用同一提示组件，本轮未逐一执行这些弹窗的不可选分支。
