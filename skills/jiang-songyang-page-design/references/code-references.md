# 迈杰仓库内的可选代码索引

仅在任务明确修改 `mj_program_platform` 时读本文件。独立 HTML 和其他项目按 skill 内的布局、状态和交互参考生成。以下路径相对迈杰仓库根目录。实施前按仓库指令查调用链并读目标 App 的约定。

完整取证保留在仓库 `docs/design/interaction-design-audit-2026-12-03.md`，无需为每个小改动加载整个审计。不要把静态源码检查表述成全部应用已运行验证。

## 平台和模板

| 路径/符号 | 复用价值或生成时的注意点 |
| --- | --- |
| `skills/mj-platform-standards/SKILL.md` | 平台统一入口；按任务读取视觉、交互、权限、工程参考 |
| `platform_runtime/scaffold.py::_starter_frontend_files` | 正式脚手架复制真实 starter 的整个 `frontend/src`，不是只有备用字符串模板 |
| `apps/starter-app/frontend/src/platform-tokens.css` 与 `styles.css` | 视觉基线与既有变量；不另建近似 token |
| `apps/starter-app/frontend/src/components/examples/ExampleDetailDrawer.vue` | 详情分组、双列图标标签、浅分隔线和状态标签；多行字段按本 skill 使用整行固定高度输入框 |
| `apps/starter-app/frontend/src/components/examples/ExampleTable.vue` | 双行表头、列边界、冻结列、编号与状态的字段样式。生成新页面时按本 skill 校正整行打开边界、真实草稿、分页、必填与默认范围 |
| `apps/starter-app/frontend/src/components/examples/ExampleFields.vue` | 搜索单选和多选、气泡单选和多选、年月日时分／年月日／年月、附件选取和拖入、支持粘贴的富文本 |
| `packages/platform-ui/src/PlatformDetailDrawer.vue` | 复用外壳、焦点和层级；调用方仍需业务快照、dirty/busy 和父导航保护 |
| `packages/platform-ui/src/PlatformTableFilterMenu.vue` | 完成/外点应用、Esc 取消的多选核心行为；验收失焦与键盘边界 |
| `packages/platform-ui/src/PlatformSearchSelect.vue` | props/插槽可能切换基本与增强实现，核对实际展开形态 |
| `packages/platform-ui/src/PlatformAttachmentField.vue` | 选文件、预览/下载事件不等于真实上传；不复制通知业务专用文案 |
| `packages/platform-ui/src/api-client.js` | 认证、权限、身份变化和超时分开处理；不把所有 403 都变成退出登录 |

这些是适配差异，不授权每次设计页面都顺手重写全平台模板。确需共享扩展时按平台规范控制范围并验证现有使用方。

## 用户最认可的业务参考

- `apps/crm/frontend/src/components/crm/CrmOpportunityFunnel_web.vue`：卡片与阶段信息组织。取证时 `validateAndSave` 仍有阻断必填，`changeStage`/`applyStageChange` 修改编辑草稿；不能当作已完成拖阶段保存。
- `apps/crm/backend/crm_api/crm/views.py::_validate_manual_opportunity_stage_change`：系统阶段、已签合同及失败/放弃的真实限制。完整度提示与受控阶段授权必须分开。
- `apps/crm/frontend/src/components/crm/CrmVisitManagement_web.vue`：拜访日历的人员、月/周/日联动；历史查看的规则不自动等于未来排期规则。
- `apps/crm/frontend/src/components/crm/CrmCustomerManagement_web.vue`：桌面客户管理的双行表头、显式列宽、序号和名称冻结、地图/列表筛选联动和详情复用。名称和参与人用 `apps/crm/frontend/src/styles/index.css` 的 `.crm-line-clamp-3` 在本列内最多换三行。
- `apps/product-archive/frontend/src/components/product-archive/ProductArchiveProductsPage_web.vue`：冻结列、分类筛选、分组表头。
- `apps/product-archive/frontend/src/components/product-archive/ProductArchiveListViewSettings_web.vue`：用户确认的视图管理布局、整行拖动和焦点与筛选状态。验收参照 `apps/product-archive/frontend/tests/product-view-management.browser.mjs` 的 1440px 和 1024px 桌面场景。
- `apps/product-archive/frontend/src/components/product-archive/ProductArchiveWorkspace_web.vue`：列目录先执行字段权限再应用个人配置，`hasUnsavedProductArchiveChanges` 汇总多处草稿，`loadProductListData` 处理请求序号/在途复用。现有成功通知不是新页默认。

## 任务系统的选择性复用

- `apps/task-management/frontend/src/components/TaskWorkspace.vue`：取证时实际节点详情入口位于此，不凭 `TaskDetailDrawer.vue` 文件名就判定调用位置。
- `apps/task-management/frontend/src/taskNodePresentation.js`：主动作/悬停动作分层，避免将所有流程操作塞进卡片。
- `apps/task-management/frontend/src/components/TaskCardDrawer.vue`：悬停退出宽限、动画、相邻卡片让位与锚点跟踪；复用的是连续可操作性，不只是外观。
- `apps/task-management/frontend/src/components/TaskProcessLayout.vue`：业务对象信息与办理输入的上下文组织。
- `apps/task-management/frontend/src/components/TaskWorkflowFilter.vue`：取证时多选逐次即时应用，与本 skill 的完成/外点应用不同。
- `apps/task-management/frontend/src/taskSaveQueue.js`：版本、意图、回执核对可参考；保留失败乐观预览的旧表现不符合用户要求的轻量操作回退。
- `apps/task-management/backend/task_management_api/task_workflow_policy.py`：真实角色/状态/动作授权；前台阶段简化不改服务端权限。

## 其他业务按需参考

- 开发管理 `apps/dev-management/frontend/src/components/product-development/WorkspacePageStack.vue`：关联工作区、缓存与返回。
- 报销 `apps/maijie-expense/frontend/src/components/expense/ExpenseApplicationPage.vue`：保存草稿与提交分开、快照识别修改；不泛化票据专属约束。
- 采购 `apps/procurement-management/frontend/src/workspaces/ProcurementBusinessWorkspace.vue`：模块依赖与 dirty/busy 向父级传播。
- 仓储 `apps/warehouse-management/frontend/src/pages/WarehouseInventoryPage.vue`：可见范围和可操作范围的区别，不用普通档案规则替代库存规则。

跨 App 复用共享组件、正式 API 与约定，不直接引用其他 App 的内部业务源码。示例/演示页面的存在不证明其后端能力已接通。
