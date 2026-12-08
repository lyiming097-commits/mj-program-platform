# 采购合同详情布局

2026-11-05 后续调整：桌面端已改为[直接打开统一合同表单](contract-window.md)，本页抽屉布局继续适用于手机端；以下桌面截图和验收记录保留为历史。

合同抽屉仅展示合同资料，普通采购合同和委外合同使用同一内容边界。继续使用共享 `PlatformDetailDrawer`，默认桌面宽度 50vw、手机全宽，正文独立滚动，操作栏固定。

- 合同信息：供需双方、采购负责人、审批人、签订日期、约定交货日期、交货地址、联系人和合同金额。
- 物料明细：读取完整合同全部明细及后端行金额，不显示当前行的执行标记。
- 合同条款与签章：普通合同展示备注约定、质量、结算、运输和双方签章资料；委外合同展示加工要求、包装、验收及双方签章资料。
- 合同文件：沿用合同版本状态、预览和 PDF 下载。当前单行 PDF 模板不支持多行预览/导出，保留明确的阻断提示。
- 合同版本与审批记录：只读取服务器的合同版本与审批轮次，显示版本、金额、提交人、审批人、审批时间和意见，不混用采购执行操作历史。
- 合同操作：编辑合同、提交采购审批、处理采购审批、确认下单，沿用原权限和版本校验。

合同抽屉删除履约仓储、到货、验货、退货、加工进度、任务关联调整、采购用途、通用附件/历史和节点催办的渲染代码、事件及专属样式，不用折叠或隐藏保留无关内容。

现有执行能力由独立的 `PurchaseExecutionDrawer` 承接：采购计划单号打开合同；“查看 / 跟进”“退货进展”和异常数量打开执行详情；备料中的“到货情况”也打开执行详情。执行详情复用原仓储事实、到货跟进、退货登记和委外进度组件，权限保持原规则，不新增 API 或业务流程。

合同与执行详情共享 `purchase` URL 参数；`purchaseView=execution` 标识执行详情，普通合同不携带该参数。支持直接访问、刷新和浏览器历史；关闭时移除详情参数。桌面打开两种详情都保留父任务、节点与备料草稿；后续打开合同会清理执行视图参数。

## 验证

```bash
PROCUREMENT_TEST_PYTHON="$PWD/.local/venvs/procurement-management/bin/python" node --test apps/procurement-management/frontend/tests/contract-layout.integration.test.mjs apps/procurement-management/frontend/tests/contract-context.integration.test.mjs
npm --prefix apps/procurement-management/frontend run build
npm --prefix apps/procurement-management/frontend test
```

布局测试覆盖多行明细及金额、普通/委外合同条款、审批记录、无关内容移除、催办请求移除、预览导出、审批下单、独立执行详情、刷新与浏览器历史，以及 1440×900、1024×768、390×844 无页面横向溢出。上下文测试覆盖备料草稿、合同编辑保存与放弃、到货详情返回、浏览器历史和 Esc。测试使用临时数据库与独立浏览器上下文，退出后自动清理业务验收数据。

截图输出至 `/tmp/procurement-contract-overview-1440.png`、`/tmp/procurement-contract-layout-{1440,1024,390}.png`、`/tmp/procurement-contract-outsourcing.png` 和 `/tmp/procurement-contract-parent-restored.png`。

2026-11-05：布局 3 项、合同上下文 4 项浏览器回归及前端构建通过，合同截图已人工核对。全量单元测试 211/212 通过，剩余失败为工作树中既有的 `ReservationCancellationDialog.vue:6` 禁用原因提示检查，本次未修改该文件。构建仍有既有大包体积提示。未部署。
