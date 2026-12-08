# 任务详情节点卡片

2026-11-24，统一前端预览，未正式部署。仅任务前端改动，无后台、数据库迁移或生产业务数据修改。

## 展示规则

真实详情入口为`TaskWorkspace.vue`的共享抽屉，脑图、列表和工作台原地详情均使用同一实现。`.mvp-task-detail-card`仅为具有“任务摘要”可访问名称的分组容器，内部渲染实际`MindMapNode variant=detail`，不再单独拼装一套节点外观。

- 顶部标题、负责人、日期、倒计时、状态、周期、来源合并到一张放大的节点卡片。标题使用14px、400普通字重；只读标题保留显式换行（`white-space: pre-wrap`），最多显示3行。
- 标题编辑使用原生`textarea`，支持显式换行和自动折行，最多可见3行，超出后内部滚动。保存完整文本，不按可见行数截断；此规则覆盖初版“不再截到三行”的说明。
- 负责人／开始～预计完成／倒计时在第一信息行靠右；第二信息行依次为审批圆圈、短期／长期、状态，周期在左、状态在右，来源保持靠右及既有定位。此顺序与普通脑图、列表及任务池共享卡片一致，仍遵守字段显隐配置。
- 审批圆圈复用`TaskApprovalToggle`，包裹`UserRoundPen`图标，蓝色表示`completionConfirmationRequired=true`、灰色表示false。沿用原发起方`canEditCompletionConfirmation`权限双向切换，完成申请待确认（`pending_confirmation`＋`complete`）时不可改；与周期共用显隐，隐藏周期时同步隐藏圆圈。保存走原任务队列、版本、幂等及失败重试。
- 阶段色共用任务节点的 CSS 变量映射，日期复用 `TaskNodeDateRange` 与 `taskNodeDateFields`，倒计时复用 `taskDeadlineBadge`。当年日期显示月日，跨年显示两位年份，缺日期沿用 `??-??`。实际完成日期只读，当年显示`MM-DD`、跨年显示`YY-MM-DD`；不显示结束任务的倒计时。
- 本体和引用都显示来源，复用 `TaskSourceLink` 的路径提示与定位授权；详情加载或失败时不开放来源点击。
- 移除顶部节点面包屑路径、“任务信息／节点信息”切换条及右上保存中数量提示。卡片下方依次为任务标签、详情、附件，取消独立完整字段表格；此规则覆盖此前展开字段的分行布局。
- 授权详情GET成功后自动建立可编辑草稿，不聚焦标题；普通打开不读取人员目录，仅在标题编辑或分配负责人需要时懒加载。加载中、失败、只读、代看及路径节点不自动进入编辑。该规则覆盖此前“查看态周期／审批即时保存”和手动进入编辑的约定，脑图外部节点的即时保存行为不在本次变更范围。
- 实际节点的标题、负责人、日期、周期、审批、标签、正文及附件共用详情草稿。无“编辑”“取消”按钮；真实字段指纹变化时底部仅显示保存，clean时流程、来源、更多和处理记录可用。双击标题进入编辑时显示蓝框，结束后恢复原节点样式；正常打开不抢输入焦点。
- 保存使用确认式提交：成功后按最新任务结果和权限重建clean草稿，继续可编辑；失败保留草稿，抽屉内通过`role=alert`显示错误。双窗dirty草稿保留原编辑基线和版本，失权及迟到响应不得复活旧详情；离开时的未保存保护保持。
- 隐藏卡片发起人及可见加载横条，保留ARIA busy、加载失败提示和重试入口。关联任务、处理记录、历史和流程操作继续沿用原权限；有草稿修改时避免并行改写。
- 审批圆圈与备用创建表单中的“任务类型”沿用原“完成确认”布尔字段、选项及配置权限，不新增另一套任务类型语义。
- 详情和备用创建表单均移除参与人控件。历史参与人数据仍保留在任务、草稿及保存基线中，差量PATCH仅在参与人实际变化时提交该字段；普通标题、负责人等编辑不得清空参与人，包括已不在当前人员目录中的历史人员。

卡片只是详情展示，不挂载画布节点的拖动、选择、测量和快捷键逻辑。只读取已有授权任务信息，不为卡片读取整棵树或扩大权限。工作台详情使用本地业务日期时钟，并在重新打开时刷新，避免常驻页面跨日后倒计时停在昨天；不触发工作区加载。

## 同日补充：标签整框与节点编辑区

- 桌面`TaskLabelsInput`将已有标签和输入放入单一圆角边框，内容自然换行。点击框内空白聚焦输入，焦点在框内时整框高亮；回车／失焦添加、×删除、IME和去重规则保留，移除独立添加按钮。手机沿用原布局。
- 全局共用`MindMapNode`的非独立控件区域均作为标题编辑区，双击卡片空白可按原权限编辑标题；编辑中点击内部空白不触发失焦保存或退出编辑。负责人、日期、周期、审批、来源、完成和折叠等独立控件保持原动作，不因扩展标题区域而误触发编辑。
- 只调整上述编辑交互，沿用现有草稿、保存、只读及失权保护；不修改历史排版、后台或数据库，不正式部署。

本补充使用隔离业务mock，最终合并构建和以下6项浏览器回归全部通过，产品源码在最终构建后未变。下方自动编辑日志属于前序版本，不代替本补充验收。

- 最终隔离构建通过：`/tmp/task-labels-node-edit-final-build-20261124.log`，产物`/tmp/task-labels-node-edit-final-20261124/`，仅既有大chunk提示。
- 最终静态标签浏览器回归1/1通过：`/tmp/task-labels-combined-frame-final-browser-20261124.log`，截图`/tmp/task-labels-browser-fJojHG/task-labels.png`。前序源码回归1/1：`/tmp/task-labels-combined-frame-browser-20261124.log`，截图`/tmp/task-labels-browser-H3zU78/task-labels.png`已目视核对。
- 最终静态节点摘要回归1/1通过：`/tmp/task-node-edit-surfaces-final-detail-20261124.log`，截图`/tmp/task-detail-summary-oijzrf/`。覆盖空白区双击编辑、编辑中点同节点不失焦，保持原textarea及选区，原生撤销和IME。
- 最终静态共享工作台详情1/1通过：`/tmp/task-node-edit-workbench-final-browser-20261124.log`，截图`/tmp/task-dashboard-detail-RJyBve/`，覆盖原地编辑及权限、草稿和忙态保护，无页面错误或意外API。
- 节点表单／滚轮／拖动源码回归3/3通过：`/tmp/task-node-edit-surfaces-pan-20261124.log`，截图`/tmp/task-node-edit-surfaces-ZmmaMz/`。覆盖任务及纯文本节点空白编辑区、原生标题编辑，以及鼠标滚轮缩放、触控板平移／捏合、左右键拖动原行为。
- 最终标签、摘要、共享详情及节点交互截图已目视核对。统一预览管理器健康、任务页200，最新标签样式及节点`preserveNodeRenameFocus`可访问。未正式部署，无生产业务写入。

## 验证

浏览器使用隔离登录上下文和全业务 API mock，不写生产业务数据。

本次自动编辑改造的最终验证：

- 隔离静态构建通过：`/tmp/task-detail-direct-edit-final-build-20261124.log`，产物`/tmp/task-detail-direct-edit-final-20261124/`；仅保留既有大chunk提示，未替换正式前端。
- 最终静态详情摘要完整回归1/1通过：`/tmp/task-detail-direct-edit-final-browser-20261124.log`，证据`/tmp/task-detail-summary-n5CgPE/`。覆盖自动建立草稿、普通打开不聚焦／不查人员目录、真实dirty显隐、确认保存与失败保留、权限及上下文保护。
- 最终静态工作台共享详情完整回归1/1通过：`/tmp/task-dashboard-detail-direct-edit-static-browser-20261124.log`，证据`/tmp/task-dashboard-detail-hBLaVB/`。覆盖原地编辑／流程操作、权限与身份切换、草稿离开及忙态保护；无页面错误或意外API。最终摘要及工作台截图已目视核对。

以下保留前序实际节点版本的验证记录，其中旧的“保存／取消”和手动编辑断言已由上述自动编辑版本覆盖。仍为统一预览，未正式部署，没有生产业务写入。

- 最新实际节点构建通过：`/tmp/task-detail-inline-build-20261124.log`，产物`/tmp/task-detail-inline-20261124/`。实际完成日期91项单测与列表1/1回归通过，见`/tmp/task-actual-completion-board-browser-20261124.log`；最终静态元信息1/1及模态快捷键6/6通过：`/tmp/task-detail-inline-metadata-20261124.log`、`/tmp/task-detail-inline-shortcuts-20261124.log`。
- 最新摘要源码及最终静态产物回归均1/1通过：`/tmp/task-detail-shared-node-20261124.log`、`/tmp/task-detail-shared-node-build-20261124.log`；最终静态证据`/tmp/task-detail-summary-PpJfLO/`。覆盖Enter／F2／Esc／Tab、权限、草稿及失败恢复，无页面错误或未模拟接口。
- 最新静态工作台详情完整回归1/1通过：`/tmp/task-detail-inline-dashboard-final-20261124.log`，证据`/tmp/task-dashboard-detail-D5ZwEP/`。详情完成态及工作台截图`/tmp/task-detail-summary-aAtOWC/completed-1180.png`、`/tmp/task-dashboard-detail-OmP9oX/workbench-task-detail.png`已目视核对，最终草稿和1180px截图也已核对。
- 最新实际节点工作台详情源码浏览器回归1/1通过：`/tmp/task-detail-unified-dashboard-20261124.log`，证据`/tmp/task-dashboard-detail-OmP9oX/`。沿用原就地打开、流程操作、跨日倒计时、权限／身份变化、草稿离开与忙态保护、不读取任务树等断言，并验证实际共享节点、无顶部路径／切换条／完整字段表格、底部统一保存／取消，以及标题失焦后未保存草稿仍保留。
- 最终构建通过：`/tmp/task-task-fields-final-build-20261124.log`，仅保留既有大chunk提示。最终静态详情回归：`/tmp/task-task-fields-final-summary-20261124.log`；共用工作台抽屉与历史参与人回归：`/tmp/task-task-fields-final-workbench-20261124.log`、`/tmp/task-task-fields-final-people-20261124.log`，均通过。
- 真实复现并修复失败队列放弃时详情基线漏恢复周期及审批字段的问题。现放弃时同步恢复`planningHorizon`及`completionConfirmationRequired`基线，重选相同目标值不会被差量保存忽略。修复前复现：`/tmp/task-detail-discard-baseline-20261124.log`；修复后源码回归：`/tmp/task-detail-discard-fixed-20261124.log`。最终静态详情流程覆盖两个字段分别失败、放弃、重选并成功提交。
- 周期与审批列表完整回归通过：`/tmp/task-planning-approval-chips-browser-20261124.log`，覆盖鼠标／键盘、权限、完成待确认锁定、同operationId重试、业务字段及本体引用同步。最终详情审批圆圈已目视核对；统一预览健康，`TaskApprovalToggle`模块请求200，未正式部署。
- 标题与字段布局浏览器验证：`/tmp/task-detail-title-fields-browser-20261124.log`。
- 历史参与人保留与编辑回归通过：`/tmp/task-detail-ui-people-20261124.log`。覆盖历史人员已离开当前目录，标题编辑、改派、失败重试的PATCH均不携带`participantUserIds`，原数据保持。
- 共用详情抽屉构建／浏览器验证：`/tmp/task-detail-fields-shared-drawer-20261124.log`；本轮前端构建：`/tmp/task-detail-fields-build-20261124.log`。统一预览健康，未正式部署。
- 前端构建通过：`/tmp/task-detail-node-card-build-20261124.log`，产物仅用于测试，未替换正式前端。
- 来源单元测试6项通过：`/tmp/task-detail-node-card-unit-20261124.log`。
- 初版普通详情完整浏览器流程通过：`/tmp/task-detail-node-card-browser-20261124.log`。覆盖节点阶段色一致性、两行对齐、长标题换行、1180/1440/1920宽度、折叠、编辑保存、周期切换、只读／仅流程权限、已完成／终止与缺日期；标题行数和字段排列以本轮补充规则为准。
- 工作台详情完整浏览器流程通过：`/tmp/task-dashboard-detail-card-isolated-20261124.log`。覆盖原地编辑／流程操作、身份与权限变化、草稿及忙态保护、关闭焦点、跨上海零点持续打开及重新打开倒计时更新；断言不加载整棵树。
- 已目视截图：`/tmp/task-detail-summary-X4iNpO/`（普通详情、编辑、完成和长标题）、`/tmp/task-dashboard-detail-yg5Xb0/workbench-task-detail.png`（工作台）。卡片与抽屉无水平溢出。
- `git diff --check` 通过；统一前端预览管理器健康，任务前端运行正常。

验证期间修复标题样式被旧选择器覆盖的问题；工作台持续挂载的详情增加本地跨日刷新。测试等待抽屉完整子树动画后再测量，避免动画尾端位移误判溢出。一次统一预览 HMR 连接噪声通过独立测试服务复跑排除，最终浏览器流程无页面错误及意外 API。
