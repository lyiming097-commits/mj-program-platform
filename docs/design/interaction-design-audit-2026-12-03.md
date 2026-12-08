# 页面设计取证与现有实现差异

日期：2026-12-03（北京时间）。目的：为个人页面设计规范取证，降低未来生成后的返工，不是全平台功能修复或生产验收。

## 1. 检查范围与结论边界

本轮在当前工作树中进行，保留所有原有修改。先读取平台规范和相关 App 约定，并使用 CodeGraph 定位实际实现，再追踪关键源码。

- 盘点全部 26 个 `app.manifest.yaml` 应用。
- 全文静态扫描 2,777 个应用前端 JS/TS/Vue/JSX/TSX 非测试文件，共 675,416 行，检查共享组件、导航保护、状态记忆、拖动、校验和并发处理等机制的线索。
- 全文静态扫描 2,361 个后端 Python 非测试、非迁移文件，定位 API、权限、版本/锁、历史和软删除线索。
- 盘点 43 个共享界面 JS/Vue 文件，重点阅读抽屉、选择器、表头筛选、附件和 API 客户端。
- 深入阅读模板的新增/编辑/保存/筛选/详情/离开链路，CRM 商机/日历/地图的关键交互，产品档案的动态列/字段权限/加载/保存保护，任务的卡片动作/悬停/详情/保存队列/服务端流程授权。
- 补充核对开发管理、报销、采购、仓储、排程、原型、审批、售后等不同形态的实际入口或代表流程，其他应用核对入口、导航和通用机制。

扫描排除依赖、构建产物、导出演示、离线副本、历史目录和测试文件；CSS 参数另按模板取证。文件数以本轮工作树为准。

**全文静态扫描不等于逐行人工审阅，更不等于所有应用经过运行验证。** 关键词命中只用于定位，例如名为 `confirm()` 的业务函数并不证明使用了浏览器原生确认。本次没有据此把所有候选都列为缺陷。

本轮没有修改应用运行代码，没有执行浏览器交互、全平台测试、生产写操作或部署。下面对现有行为的判断来自所列源码，测试文件仅作为既有契约证据，不宣称本轮测试通过。

## 2. 全应用覆盖表

前端数字采用非测试 JS/TS/Vue/JSX/TSX 的同一口径。所有应用均完成目录、入口线索和静态机制扫描；深入程度在最后一列说明。

| 应用 | 前端文件 | 本轮重点 |
| --- | ---: | --- |
| starter-app | 19 | 深读真实脚手架蓝本、表格、详情、新增编辑和保存链路 |
| crm | 202 | 深读商机、拜访日历、客户地图及服务端阶段前提 |
| product-archive | 87 | 深读列配置/权限、筛选、加载、草稿和保存链路 |
| task-management | 168 | 深读动作归组、悬停、真实详情入口、保存队列、流程权限 |
| dev-management | 240 | 补查工作区缓存、异步入口、跨页打开详情和离开保护 |
| maijie-expense | 134 | 补查保存草稿与提交分离、批量、票据和字段问题定位 |
| procurement-management | 532 | 补查模块按需加载、真实依赖状态与 dirty/busy 向上传递 |
| warehouse-management | 237 | 补查库存动作、公司范围、确认、处理结果和详情入口 |
| production-scheduling | 110 | 补查任务/甘特等视图及嵌入、导航和身份隔离 |
| prototype-management | 213 | 补查工作区页签、草稿、分栏和演示能力边界 |
| form-designer | 42 | 补查字段类型、字段权限、流程与提交/预览设置 |
| after-sales | 91 | 补查售前多视图及项目/工作量状态保护 |
| after-sales-2 | 112 | 补查项目与任务详情返回关系、页签、草稿传播 |
| competitive | 88 | 补查桌面导航、审核编辑保护、私有样式差异 |
| auth | 62 | 核对实际 AuthApp 入口、身份/设置与离开保护线索 |
| portal | 12 | 核对实际 PortalApp、共享外壳和 iframe 离开保护线索 |
| cable-mall | 11 | 核对实际 CableMallApp 与共享平台机制线索 |
| maijie-mall | 140 | 核对 AppLayout、路由组件及通用状态传递线索 |
| design-management | 10 | 核对应用入口、设置和草稿保护线索 |
| feedback | 32 | 核对入口、提议/任务关系与部分保存保护线索 |
| help | 23 | 核对入口、表单/详情和部分保存保护线索 |
| hr-administration | 20 | 核对组织目录入口、共享外壳和身份边界 |
| material-management | 38 | 核对 BOM 工作区与父级导航的草稿/忙碌传递 |
| procurement-intelligence | 16 | 核对入口、来源配置与权限保护线索 |
| production-order-new | 117 | 核对模块导航、CRM 关联入口与未保存保护线索 |
| reward | 21 | 核对路由、工作区/表单/详情及建议入口保护线索 |

## 3. 会导致“生成后还得改”的具体差异

### A. 模板会传播示例行为，不能盲目复制

[脚手架 `_starter_frontend_files`](../../platform_runtime/scaffold.py) 复制整个 `apps/starter-app/frontend/src` 并替换名称。只写一份“喜欢什么”的文字，而不要求生成时核对这些差异，不能保证生成结果符合偏好。

| 源码事实 | 与个人规范的关系 | 后续生成要求 |
| --- | --- | --- |
| `ExampleTable.vue` 约 744 行起整行绑定点击、Enter、Space 打开详情 | 用户选择标题/主信息触发，控件与拖动不触发 | 明确主信息入口和点击隔离，不继承整行按钮语义 |
| 同文件约 94–96 行以是否进入编辑上报 dirty | 可能出现没改东西也要确认 | 用户已确认只有真实变化才提示，应比较保存快照 |
| 同文件约 176–214 行刷新时设置 loading，失败清空 rows；模板约 716 行用加载态替换行内容 | 不利于连续查看和保持当前内容 | 首屏加载、后台刷新、失败分别处理；现有内容保留且注明结果有效范围 |
| 同文件约 374 行 `validateEditDraft` 将五类示例字段全部强制必填 | 不符合“信息完善通常不挡操作”的通用方向 | 按业务拆分当下前提和后补要求，不复制示例字段验证器 |
| 同文件日期筛选默认当年，重置恢复当年 | 示例年份限制不应成为所有台账的隐形限制 | 方案明确默认范围及重置含义 |
| 同文件空数据/无筛选结果共用“暂无数据” | 用户已要求区分 | 普通空态引导新增，筛选空态允许清除筛选 |
| 同文件 `PAGE_SIZE = 20` | 用户本轮已指定普通列表默认每页 50 条 | 新页面显式采用 50；表头和筛选行共同固定 |

以上为设计适配差异，未在本轮修改模板。

### B. “用了共享组件”不代表所有行为已经齐备

- [PlatformDetailDrawer.vue](../../packages/platform-ui/src/PlatformDetailDrawer.vue) 负责外壳、焦点、遮罩和关闭事件，使用 `suspended` 控制上层占用；它本身没有业务快照，也不会替父级导航判断脏数据。业务调用方仍需接入 dirty/busy 与所有离开路径。
- [PlatformTableFilterMenu.vue](../../packages/platform-ui/src/PlatformTableFilterMenu.vue) 约 115–171 行：多选点完成、菜单外或部分失焦路径会 apply，Esc 不 apply。专门提问后，用户已确认“完成/外点应用，Esc取消本轮”，与这一核心行为一致；键盘失焦等边界仍需实施时验收。
- [PlatformSearchSelect.vue](../../packages/platform-ui/src/PlatformSearchSelect.vue) 按 props/插槽进入基本或增强实现。新增候选底栏、远程查询等可能切换实现，应检查展开后的实际形态和键盘行为。
- [PlatformAttachmentField.vue](../../packages/platform-ui/src/PlatformAttachmentField.vue) 负责选文件、移除事件、下载/预览入口；真实上传及进度/失败由业务接入。数量超限文案目前包含“每条通知”，不能照搬到所有业务。
- [api-client.js](../../packages/platform-ui/src/api-client.js) 区分认证失效、权限拒绝、身份变更和超时。生成页面不得把所有 403 都当成退出登录，也不能将失败降级为模拟保存。

### C. CRM 的优秀体验与业务前提需要分开继承

- [CrmOpportunityFunnel_web.vue](../../apps/crm/frontend/src/components/crm/CrmOpportunityFunnel_web.vue) 的 `validateAndSave`（约 5631 行）当前仍对多个字段进行阻断校验；`changeStage`/`applyStageChange`（约 7825 行）修改编辑草稿。现有横向拖拽滚动不能解释成已经实现了卡片拖阶段保存。
- [CRM 服务端](../../apps/crm/backend/crm_api/crm/views.py) `_validate_manual_opportunity_stage_change`（约 13673 行）限制系统阶段及已签合同转换；失败/放弃另有原因与阶段约束。[既有测试](../../apps/crm/backend/crm_api/tests/test_opportunity_stage_changes.py) 同样体现此契约。
- 用户期望的普通拖阶段保存＋缺项标红需要将完整度与允许动作分开建模，并与服务器一起实施。不能仅在前端去掉 `required`。
- [CrmVisitManagement_web.vue](../../apps/crm/frontend/src/components/crm/CrmVisitManagement_web.vue) 的日历按人员、月/周/日组织拜访、考勤和日志；未来日期的历史查看入口有禁用逻辑。喜欢这个日历，不等于授权修改过去拜访或添加可拖动改期。
- [CrmCustomerManagement_web.vue](../../apps/crm/frontend/src/components/crm/CrmCustomerManagement_web.vue) 地图/列表有同步筛选与地区选中，并复用客户详情。用户已确认关联客户详情可在父详情上嵌套，不能机械套用“禁止第二层”。

### D. 产品档案值得继承的是信息组织和权限一致性

- [ProductArchiveProductsPage_web.vue](../../apps/product-archive/frontend/src/components/product-archive/ProductArchiveProductsPage_web.vue) 组织冻结列、分类筛选、价格分组表头。
- [ProductArchiveWorkspace_web.vue](../../apps/product-archive/frontend/src/components/product-archive/ProductArchiveWorkspace_web.vue) 约 3771–3862 行的列目录先受字段可见性约束，再应用个人视图和隐藏列。配置和导出必须继续服从权限。
- 同文件 `hasUnsavedProductArchiveChanges`（约 13274 行）汇集多个内联/抽屉/设置草稿，说明保护不能只盯住一个主表单。
- `loadProductListData`（约 14593 行）处理查询序号、同查询在途复用及错误；这种状态连贯性值得复用，但产品域/价格业务专有规则不能泛化。
- 保存链路仍有“产品资料已保存”等通知调用。是否存在通知实现抑制须另外沿调用链确认，不能只因用户喜欢产品表格就默认生成成功 toast。

### E. 任务系统已经有可复用分层，但不应复制全部复杂度

- 当前真实节点详情位于 [TaskWorkspace.vue](../../apps/task-management/frontend/src/components/TaskWorkspace.vue) 约 15946 行的共享抽屉，不是凭文件名选择另一个 `TaskDetailDrawer.vue`。
- [taskNodePresentation.js](../../apps/task-management/frontend/src/taskNodePresentation.js) 分离主操作与悬停操作；当前已把延期批准/驳回从脑图卡片移到工作台办理。这是源码事实，不宣称由本轮实施。
- [task_workflow_policy.py](../../apps/task-management/backend/task_management_api/task_workflow_policy.py) 根据发起/负责/管理身份和流程状态返回动作。主阶段展示精简不能改变实际授权。
- [TaskCardDrawer.vue](../../apps/task-management/frontend/src/components/TaskCardDrawer.vue) 含 200ms 离开宽限、220ms 动画、与相邻卡片/弹窗/菜单让位及锚点跟踪；这些解决的是鼠标操作连续性，不能只复制悬停外观。
- [TaskProcessLayout.vue](../../apps/task-management/frontend/src/components/TaskProcessLayout.vue) 复用只读任务卡与办理输入，避免处理时丢失对象上下文。
- [TaskWorkflowFilter.vue](../../apps/task-management/frontend/src/components/TaskWorkflowFilter.vue) 当前逐次勾选即更新；这与用户确定的新页面“完成/外点应用，Esc取消本轮”的多选默认不同。喜欢任务系统不表示这一差异也应推广。
- [taskSaveQueue.js](../../apps/task-management/frontend/src/taskSaveQueue.js) 区分本地操作意图、已确认版本、失败/核对、身份和权限变化。缺项标红与写入失败不是同一个状态。用户本轮指定新页面轻量字段/拖动失败恢复服务器原状态，因此不能直接继承现有队列保留失败预览的表现；版本和回执核对仍需保留。
- [taskMindMapPreferences.js](../../apps/task-management/frontend/src/taskMindMapPreferences.js) 按用户和视图保存选择，并迁移旧状态；[taskLastViewState.js](../../apps/task-management/frontend/src/taskLastViewState.js) 记忆上次视图。生成器需要明确长期偏好与临时筛选的记忆期限，不能随意复制 localStorage 范围。

### F. 其他应用补充了哪些必要能力

- 开发管理 [WorkspacePageStack.vue](../../apps/dev-management/frontend/src/components/product-development/WorkspacePageStack.vue)：按需加载、保留已访问页、过期导航命令不执行，适用于连续切换工作区。
- 报销 [ExpenseApplicationPage.vue](../../apps/maijie-expense/frontend/src/components/expense/ExpenseApplicationPage.vue)：保存草稿与提交分别校验，比较 cleanSnapshot 识别修改；适合参考“先留住工作、提交时校验前提”。报销的票据/收款条件属于专有业务。
- 采购 [ProcurementBusinessWorkspace.vue](../../apps/procurement-management/frontend/src/workspaces/ProcurementBusinessWorkspace.vue)：模块依赖状态、按需数据和 dirty/busy 向父层传播；不能只做页面里面的退出提示。
- 仓储 [WarehouseInventoryPage.vue](../../apps/warehouse-management/frontend/src/pages/WarehouseInventoryPage.vue)：全部公司汇总只读与具体公司办理边界，说明默认可见范围和操作范围不是同一件事。
- 排程 [WorkshopSchedulingWorkspace.vue](../../apps/production-scheduling/frontend/src/workspaces/WorkshopSchedulingWorkspace.vue)：任务、甘特等业务视图共用工作区，但桌面/嵌入入口有明确差异。
- 原型 [ProjectWorkspace.vue](../../apps/prototype-management/frontend/src/school/ProjectWorkspace.vue)：页签、分栏和草稿保护可取；“在线构建”代码明确仍是界面演示，不能将其当作已接入生成能力的依据。
- 新版审批 [Designer.vue](../../apps/form-designer/frontend/src/Designer.vue)：字段类型、字段权限和流程能力可用于设计字段契约；设计器示例表单和流程配置不是所有业务默认。
- 两套售后系统各有当前入口和项目/任务详情策略，不能混用 `after-sales` 与 `after-sales-2` 的页面规则。
- 认证、门户、商城等入口面向不同使用场景，不能把业务工作台默认抽屉规则套到登录、门户或外部客户页。

## 4. 后续形成 skill 时应保留的结构

1. 简短主入口：适用范围、偏好优先级、先出方案再实施。
2. 页面起步表：业务目标、对象、字段、动作、权限、流程和状态。
3. 通用交互契约：列表、抽屉、选择、保存、草稿、失败和连续操作。
4. 视图参考：表格、看板、日历、地图、脑图各自适用和例外。
5. 当前实现索引及差异：知道在哪里复用，也知道哪里不能原样复制。
6. 验收场景：实际操作链路、失败、权限、长内容和快速连续操作。

不可把文档中“建议/待确认”写成用户已经确认的要求，不复制完整应用进 skill，也不在本次取证中直接修改平台规范或运行代码。
