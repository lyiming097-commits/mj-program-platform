# 流程节点分栏时分组标题消失修复

## 原因与修复

桌面“待接收”“备料中”打开任务详情后，列表变窄；选择位于后部的订单编号或横向浏览明细时，负责人、产品标题随表格滚出列表，只留下原高度的灰色分组行。

标题原本已有 `position: sticky; left: 0`，宽度也按列表可视区域计算，但分组单元格继承了普通明细的 `overflow: hidden`。这个中间裁剪容器阻止标题相对于列表滚动区吸附。

隔离真实 API 复现：列表左边缘为 235px、宽度约 370px，横向滚动 1000px 后，两级标题左边缘为 -765px；仅解除分组单元格裁剪，同一滚动位置的标题左边缘恢复至 235px。两个节点结果一致，见 [诊断数据](evidence/workflow-split-groups-20261117/diagnosis.json)。

修复位于 `frontend/src/workspaces/WorkflowWorkspace.vue`：仅桌面两级分组模式的分组单元格改为 `overflow: visible`，复用既有标题吸附、容器宽度和折叠按钮。外层表格滚动区仍负责边界裁剪，普通明细保持省略和正常横向滚动。

分组灰底、按产品组重算斑马纹、任务蓝色选中、最左账套列蓝条及键盘焦点保留。手机、其他节点、共享表格和分栏响应式布局不改；1024px 下仍沿用原上下分栏。

验证期间还发现当前工作树中禁用提示包装引入的 Vue 条件结构错误，导致详情模块无法编译：`TaskFlowPartsForm.vue` 的备库数量／需求日期分支、`PrePurchaseDocuments.vue` 的选择／操作分支及 `PrePurchaseMakingDrawer.vue` 的数量／单价／交期分支。已将条件移至对应外层提示组件，保持输入绑定、禁用条件、提示和业务行为；没有撤回其他未发布功能。

## 验证与证据

新增有意义的浏览器回归：在两个节点打开真实任务详情，检查横向最左／中间／最右三处的两级标题坐标、可视宽度、长名称换行和分组行高度；滚动到最右后用键盘折叠与展开，确认不重置横向位置；1440px 下以键盘和鼠标调整分栏，关闭详情后再检查标题。覆盖 1440×900、1024×768。

同时运行原有分组、固定配色、按产品组斑马纹、最左侧选中、分页、会话折叠、详情定位、导出、加载错误／重试、旧后端提示与 390×844 手机回归。使用临时数据库、媒体目录、Auth 测试目录及独立浏览器上下文，不写生产业务数据。

最终标准命令新进程运行 **5 项通过、0 失败**，总耗时 148.64 秒（包含临时数据库全迁移）；[完整浏览器日志](evidence/workflow-split-groups-20261117/browser-complete.log)。前端 `npm run build` 通过（19.75 秒），保留既有大于 500kB 分包提示，见[构建日志](evidence/workflow-split-groups-20261117/build-verified.log)。无后端变更，不需要新增迁移或重复执行 Django 检查。

原始失败日志保留：初次最右侧坐标检查未计入边框和小数像素取整，实际偏差约 1.17px，已用独立浏览器复核并采用 2px 几何容差；曾有一次详情直达链接加载超时，后续复测通过。详情等待由 15 秒调整至 45 秒仍失败，进一步诊断捕获到上述模板编译错误（[原始诊断日志](evidence/workflow-split-groups-20261117/browser-diagnostic.log)）；不能将这些等待失败归因于单纯冷启动。修正模板后新进程五项全部通过，未更改应用或 API 超时。同一隔离后端内五项回调的早期复测也保留在 [逐项记录](evidence/workflow-split-groups-20261117/browser-recheck.json)，最终以标准命令完整通过结果为准。

| 场景 | 1440×900 | 1024×768 |
| --- | --- | --- |
| 待接收，横向最右 | [截图](evidence/workflow-split-groups-20261117/workflow-split-pending-1440.png) | [截图](evidence/workflow-split-groups-20261117/workflow-split-pending-1024.png) |
| 备料中，横向最右 | [截图](evidence/workflow-split-groups-20261117/workflow-split-purchase-1440.png) | [截图](evidence/workflow-split-groups-20261117/workflow-split-purchase-1024.png) |
| 拖动调整分栏 | [待接收](evidence/workflow-split-groups-20261117/workflow-split-resized-pending-1440.png) / [备料中](evidence/workflow-split-groups-20261117/workflow-split-resized-purchase-1440.png) | 沿用原上下分栏 |

[390×844 待接收](evidence/workflow-split-groups-20261117/workflow-colors-mobile-pending.png)及[备料中](evidence/workflow-split-groups-20261117/workflow-colors-mobile-purchase.png)手机回归通过。

[修复前截图](evidence/workflow-split-groups-20261117/before-purchase.png)、[候选修复截图](evidence/workflow-split-groups-20261117/candidate-purchase.png)保留供对比。

## 交付边界与后续

本次只进入[统一前端预览](https://oa.hzmaijie.com:4433/__preview/start?app=procurement-management)，连接现有生产 API。已核对预览服务健康及实际加载的 Vue 样式包含修复；未正式部署，无后端、API 或数据库变更。

- 已实现：两个节点分栏及横向滚动下的分组标题显示修复、阻断详情与构建的模板条件修复和真实几何回归。
- 未完成：用户确认后的统一正式发布与上线核验，优先级 P1。
- 新增技术债务：无；未采用临时妥协。
- 风险与建议：本次主要为局部样式及模板语法修复，无新增已知业务风险；既有构建分包体积提示及其他技术债务状态保留。后续修改表格裁剪或吸附规则时运行本次浏览器回归。
