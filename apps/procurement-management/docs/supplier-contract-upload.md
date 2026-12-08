# 供应商订货合同上传识别

> 历史实现与验收归档：本功能于 2026-11-20 从当前源码完整移除，以下入口、写接口和专用测试已退役，不代表现行操作。历史原件、版本及审计保留；正式环境接口关闭需配套后端统一发布。当前范围与验证见[移除记录](remove-supplier-upload-20261120.md)。

桌面“任务执行 → 备料 → 成品采购／零部件采购”提供“上传供应商合同”。逐项模式入口位于物料行，按供应商合单时位于供应商分组公共操作区；不跨产品或跨任务分配。既有普通采购草稿及退回单可在合同窗口“上传供应商合同／更换供应商原件”，保留原采购行 ID 及任务分配。委外不提供入口；手机保持现有办理入口。

共享抽屉中依次选择原件、本地识别、编辑校对、匹配本次需求并保存。支持 PDF、JPG/JPEG、PNG，最大 50 MB，PDF 最多 40 页，图片不超过 4000 万像素。后端验证实际文件签名、图片可读性和 PDF 加密状态。公共文件校验、PDF 渲染、RapidOCR 引擎由 `documents/recognition.py` 提供；销售任务和供应商合同使用各自解析器。

供应商合同号独立于内部采购编号。可校对签订日期、交期、地址、交付运输及结算／质量条款，逐行校对物料、规格、单位、数量、单价、金额和备注。缺失识别字段保持空白；识别失败保留浏览器内原件及草稿，可重试或人工补录。没有服务端识别草稿；确认保存前不创建采购业务记录。覆盖已有字段与更换所选原件均经过确认，离开、刷新、浏览器历史等沿用原页面的未保存及办理中保护。

## 校验与保存

只允许匹配本产品选定的具体需求行，同物料不同 BOM 位置保留独立来源。未歧义的编码／名称、规格及单位可预匹配，重复行必须人工确认。合同数量须精确等于采购缺口及明确填写的额外备库；数量最多六位小数、单价四位、金额两位，采用十进制字符串传输。逐行按数量乘单价舍入到分后合计；填写的原件行金额或总金额不一致时阻断，并提示对应行。库存完全覆盖的选中行仍参与共享库存预算与正式预留，但不进入合同明细。

服务端重新校验岗位、对象、有效账套、Auth 员工、供应商及物料、任务／BOM 版本、库存依据、需求额度和精确金额。新增上传适配既有备料命令及仓储预留编排，不复制另一套库存逻辑。数据库内采购、分配、备料登记、附件记录和合同版本在同一本地事务提交；本地失败清理新写文件并按既有规则补偿正式预留。仓储确认未完成时保留已提交记录和原件，锁定草稿内容并核对原请求，不误删已提交原件。

上传原件纳入版本签名，冻结文件及校对快照，历史版本保持原件可读。草稿／退回单更换原件或内容后生成新版本，旧审批不能复用。普通编辑器修改结构化数据仍会使当前生成版本失效，提交前重新生成版本并审批；不得更改为委外或切换供方。上传原件的合同不能再合单。

## 接口

统一前缀 `/api/procurement-management/`，使用原有 Auth 会话与同源保护。

| POST 路径 | 请求及结果 |
| --- | --- |
| `purchases/recognize-supplier-contract` | multipart `file`；返回 `item` 含表头、`lines`、`warnings`、`recognizedText`。无业务写入。 |
| `tasks/{id}/flow/preparation/from-supplier-contract` | multipart `file + payload`；`payload` 为 `SupplierPreparationInput`，包含原备料输入及 `contract`。HTTP 201 的 `item` 沿用备料结果，增加 `purchaseOrderId/purchaseLineId/contractId`；有正式预留时沿用 `reservationStatus` 等恢复字段。 |
| `purchases/{id}/supplier-contract` | multipart `file + payload`；`payload={operationId,expectedVersion,contract}`。返回 `item={orderId,lineId,version,contractId}`。只允许草稿／退回单。 |

`contract` 包含 `number/supplierProfileId/buyerUserId/approverUserId/partiesConfirmed/header/totalAmount/lines`。`partiesConfirmed` 必须为 true，确认原件供需方与账套、供应商一致。`lines[]` 包含 `sourceId/itemId/unit/quantity/unitPrice/lineAmount/requiredDate/note` 及可选识别物料信息。新建时 `sourceId` 为任务产品或本轮 BOM 行 ID，更换时为原采购行 ID。明细必须完整覆盖本次实际采购范围，不通过物料编码合并来源。

同操作 UUID、同人员、同校对数据及原件重试返回原结果，改内容返回 409。新建使用既有 `TaskFlowCommand`，更换使用 `SupplierContractCommand`；PostgreSQL 通过事务锁处理并发。同账套已被其他采购单使用过的原件摘要返回 `409 DUPLICATE_FILE`，历史版本也参与去重。已制单需求返回 `409 CONTRACT_SOURCE_EXISTS`，引导在原单上传；数量、物料及金额分别返回 `CONTRACT_QUANTITY_MISMATCH`、`CONTRACT_ITEM_MISMATCH`、`CONTRACT_AMOUNT_MISMATCH`。

## 审批与进度

保存后为采购草稿，继续“提交采购审批 → 审批通过 → 确认下单 → 下推仓库”。普通下推接口、账套绑定公司、分行及批量规则保持原口径。审批下单前禁止下推；上传和下推只记录采购办理，不代表入库。备料物料到位及产品齐套继续依据已有正式库存预留和实际入库／退回事实计算，没有新增进度指标。

## 验证入口

- `business_tests.test_supplier_contract_upload`：多行多页解析、实际本地 OCR、文件／权限／版本／数量金额校验、原件更换、幂等、回滚、共享库存预算、预留补偿及恢复、审批下推与入库退回进度。
- `business_tests.test_supplier_contract_postgresql`：相同／变化内容并发提交、同账套重复原件竞争、原件不可变与同账套数据库约束。
- `frontend/tests/supplier-contract-upload.test.js`：重复物料精确匹配、缺失字段、十进制金额及完整需求。
- `frontend/tests/supplier-contract-upload.integration.test.mjs`：隔离真实采购 API 的成品／逐项／分组入口、识别回填和失败、逐行差异、保存、当前及历史原件、替换、审批、未保存保护和手机入口回归。OCR 回填用端点桩，真实 OCR 另由后端验证。

验收使用自动清理的隔离数据库及媒体目录，不向在线仓储写入验收单据。截图保存在 `docs/evidence/supplier-contract-upload/upload-{1440,1024}.png`。本轮只新增桌面入口，不部署。

## 本轮验收结果（2026-11-12）

| 项目 | 结果 |
| --- | --- |
| PostgreSQL 相关后端测试 | 94 项通过，包含供应商合同、销售上传识别、备料与正式预留、合单、采购及仓储协作回归；隔离测试库自动销毁。 |
| 前端领域测试 | 38 项通过，覆盖合同校验、到货进度、供应商分组、备料计划及仓储协作。 |
| 真实 API 浏览器测试 | 两条场景均通过：逐项／供应商合单与原件历史版本；成品采购识别校对至审批、确认下单和下推仓库。下推后无入库回执时备料进度保持为 0。 |
| 布局与终端 | 1440×900、1024×768 无页面横向溢出，宽明细表在抽屉内滚动；390 像素手机页面未出现新增上传入口。 |
| Django 检查与迁移检查 | `manage.py check`、`makemigrations --check --dry-run` 通过；开发容器已应用 0059、0060 迁移。 |
| 前端构建与差异检查 | 构建及 `git diff --check` 通过；构建仍提示已有主包体积超过 500 kB。 |

全量禁用反馈扫描仍报告供应商往来、成品入库、销售任务及车间等现有组件的问题，新增上传组件与入口未被报告。全平台遮罩扫描仍因 `apps/task-management/frontend/src/components/MindMapNode.vue:1332` 的直接遮罩关闭绑定失败；本功能复用共享抽屉，没有新增自制遮罩。这些范围外问题未在本轮修改。

浏览器中的 OCR 成功回填写入使用端点桩，实际本地 OCR 与多页解析另由后端测试覆盖；普通供应商合同版式不固定，低质量扫描件或复杂合并表格仍需人工校对。未部署。
