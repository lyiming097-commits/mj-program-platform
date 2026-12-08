# 文本脑图交互与左右分支（2026-11-08）

## 显示设置（2026-11-11，统一预览）

本轮尚未正式发布。文本脑图画布去掉点阵，使用已有浅灰色 `--task-tree-surface`；右上角增加“更多设置”，只包含“专注模式”和“全局缩略图”，默认均关闭。

- 专注模式复用任务脑图 `focusModeCollapsedTreeNodeIds`：点击分支旁的展开／收起控件时保留当前父路径，收起其他分支；不改内容和父子关系。关闭开关不重置已折叠位置。搜索定位与右键“仅下级／逐级”仍沿用各自操作，不强制套用专注模式。
- 全局缩略图复用 `MindMapCanvas` 的完整交互，支持点击／拖动定位；画布已能完整容纳当前展开内容时自动隐藏。文本脑图为右下角缩放控件预留底部空间，普通任务脑图仍使用原默认位置。
- 设置由用户身份（含代理上下文）与文档 ID 隔离，仅保存在本浏览器；切换文档与刷新后恢复。同张图双开共用这两个开关，但每个面板的折叠、缩放和视口独立。不写正文，不加入撤销历史，不发业务保存请求。
- 设置浮层显示当前脑图名，使用原生复选框；打开聚焦首项，Esc 关闭并归还触发器焦点，Tab 可离开，点击外部、切换图／面板、窗口变化时收起。两个面板的浮层 ID 独立。尺寸按本应用既有最小 1180px 桌面范围验收。

验证记录：构建 `/tmp/task-text-settings-build-20261111.log`；15 项会话、缩略图与布局单测 `/tmp/task-text-settings-unit-20261111.log`；新增设置浏览器验收 `/tmp/task-text-settings-settings-final-20261111.log`，既有双开流程 `/tmp/task-text-settings-browser-20261111.log`。首次新增测试未等待文档切换完成便刷新，修正为等待 URL 和设置恢复后复验。浏览器全部使用隔离 API，不写生产数据。

最终固定构建验证：新增设置、既有双开和文本脑图完整操作流程共 3 项全部通过，见 `/tmp/task-text-settings-frozen-browser-20261111.log`。此前开发服务完整流程在删除确认阶段被页面重载打断，固定构建回归排除了该干扰。截图 `/tmp/text-mindmap-settings-qNAPbP/settings-and-overview.png` 和 `split-settings-1180.png`；纯灰底、开关位置、双开布局及缩略图避让均已检查。临时固定构建服务验证后关闭，统一预览继续运行。

## 历史发布

状态：用户明确“部署”后，已于 2026-11-08 正式发布 `text-mindmaps-sides-20261108-v1`，随后发布本页签及菜单调整 `text-mindmaps-tabs-20261108-v1`。接续另一个窗口已完成的四项交互调整，并实现根节点左右分区拖放。只针对“任务管理系统 → 文本脑图”；原任务脑图不启用左右布局。左右分支版本的正式基线是 `text-mindmaps-numbering-20261108-v1`。

## 逐级含义澄清（2026-11-09，已发布）

用户明确“逐级”表示一次展开所选节点的全部递归后代，而非每次只多展开一层。保留按钮名称、菜单布局与键盘操作；点击“逐级”遍历整条分支，清除每一层的折叠状态，直到叶子节点。重复点击不收起已经展开的内容。

“展开”文字和“仅下级”仍只显示直属下级。多选按已去重的根分支分别完整展开，未选中的兄弟分支不受影响；继续使用原浏览偏好记录，不写节点正文或修改父子关系。改动仅在 `TextMindMapWorkspace.vue`，普通任务脑图、后端和数据库不变。本节替代下方旧“逐级每次一层”的交互定义，历史发布记录保留。

验证：前端构建通过；现有文本脑图完整浏览器流程通过，展开部分验证根节点一次打开四层后代、重复点击保持展开、仅下级恢复一层、只展开所选分支且保留兄弟分支折叠，以及多选两个分支同时完整展开。测试使用隔离 API，未写入生产业务数据。开发日志位于 `/tmp/task-text-expand-all-20261109-ye6KuP/`；已检查截图 `/tmp/text-mindmaps-browser-XKunAz/expand-all-menu.png`。用户确认后已正式发布，记录如下。

### 全部分支展开发布记录

- 完成时间：2026-11-09 02:49:46 UTC（上海时间 10:49:46）。发布目录：`backups/apps/task-management/text-expand-all-20261109-Pil2oG/`。
- 前端镜像：`mj_program/task-management-frontend:text-expand-all-20261109-v1`，ID `sha256:81e0e55c1d2fb7b7c9131072380244b6969c79800c4667f6882de6b65398792e`。
- 基于线上前端 `audit-fixes-20261108-v1` 的冻结输入，仅带入 `TextMindMapWorkspace.vue` 与对应浏览器回归，构建依赖和共享组件保持原版，未带入其他窗口改动。归档及精确差异见 `source-and-build-inputs.tar.gz`、`source.sha256`、`input-differences.txt`。
- 候选页面与正式域名页面各通过文本脑图完整浏览器回归，业务 API 均使用隔离夹具。正式截图 `/tmp/text-mindmaps-browser-m4ZYfW/expand-all-menu.png` 已检查；候选及正式截图已归档到 `browser-evidence.tar.gz`。
- 已备份任务数据库，`task-management.dump` 通过 `pg_restore --list` 和 SHA-256 校验；未执行迁移、数据整理或生产测试写入。仅替换任务前端，API 保持 `daily-create-fix-20261109-v1`，worker、数据库及其他正式服务保持原容器和启动时间。
- 首次发布校验将另一个窗口正在更换的临时容器 `mj_consolidation_migration` 计入服务变化，触发自动回退；已核实它使用售后应用镜像及服务标签，独立于本次任务发布。保留首次备份与回退记录到 `attempt-1/`，仅对这个已确认的临时容器单独记录生命周期，所有正式服务仍严格核对；同一前端镜像重新发布后通过验收。没有操作或停止该外部临时容器。
- 正式 HTML、JS、CSS 返回 200 且与冻结产物一致，HTML 禁止缓存、哈希资源长期缓存；任务 live／ready 正常，未登录工作区和文本脑图读取仍返回 401，发布日志无异常标记。
- 证据：`candidate-browser.log`、`published-browser.log`、`public-verification.log`、`task-containers-after.txt`、`deployment-completed.txt`。候选页面服务已退出，统一预览未重启；发布状态文档在上线后补记，不改已冻结镜像。
- 必要时持有平台发布锁，使用同目录 `compose.base.yaml`、`compose.apps.yaml`、`rollback.override.yaml` 仅对 `task-management-frontend` 执行 `up -d --no-deps --no-build`，回到 `audit-fixes-20261108-v1`；不回退 API 或数据库。

## 后续菜单调整（已发布，逐级定义已由上节替代）

用户在上述发布后确认：移除文本节点右键菜单的“收起”整行；“展开”保留“仅下级／逐级”，不再提供“全级”。点击“展开”文字等同于“仅下级”，仅打开选中节点的直属下级。点击“逐级”每次打开该分支最近一层尚未展开的节点；后面还有下级时继续折叠，反复点击直到全展开，已全部展开时保持原样。父子多选去重后分别处理各根分支，不改节点结构或正文，继续保存浏览展开状态。节点旁圆形展开／收起控件保留。

本次复用原菜单布局、方向键导航和焦点归还，不修改普通任务脑图菜单、后端接口或数据库。下文“下级／全级”“收起”描述为上一正式版本的发布记录，以本节为后续菜单约定。

## 底部脑图页签（已发布）

用户后续追加：参考门户“首页／后台管理”等应用页签，在底部每个脑图名称右边固定预留删除叉，不依赖选中或悬停。点击叉使用现有确认弹窗，明确脑图名称及删除整图的后果，取消不写入；不把叉嵌套进 tab 按钮。删除仍为原接口软删除，只有当前用户自己的文档可操作。

- 长按名称 300ms 后进入拖动，页签半透明，目标位置有蓝色插入线；在页签条边缘连续横向滚动。松手保存新顺序，Esc、指针取消、窗口失焦或在条外松手取消，不触发误点击。短按仍切换脑图，关闭叉不参与拖动。
- 拖动不复制或删改节点，使用现有 `sortOrder` 与保存队列；移动非当前页签时先保存当前草稿，再选择被拖动脑图保存其排序。保存失败仍有草稿、重试和离开保护。焦点在页签时可用 `Alt + Shift + ← / →` 调整顺序，普通方向键／Home／End 继续切换。
- 删除未选中脑图不切换当前内容；删除当前图后优先选右侧相邻图，无右邻则选左邻。最后一张删除后保留空态，不在当次删除后立即补建；再次进入时的默认脑图1创建规则不变。
- 右侧“脑图管理”按钮和原管理面板移除。整图复制与“已删除脑图”入口位于页签右键菜单，也支持 `Shift + F10`；恢复抽屉仅用于已删除文档。无脑图时在空态提供恢复入口。快捷键说明独立保留。
- 删除／恢复写入使用原操作 UUID 自动重试，重复确认被管理状态阻止；失败显示持续错误，不能假装已删除。只有后台确认后才从页签移除。恢复列表按需加载，首屏不额外请求已删除正文或目录。

实现文件：`frontend/src/components/TextMindMapTabs.vue`、`TextMindMapWorkspace.vue`；回归沿用 `frontend/tests/text-mindmaps.browser.test.mjs`。UI 遵循平台与前端界面规范，复用门户页签的结构和原任务色板；可访问性规范用于原生按钮、焦点、菜单键盘及非拖动替代操作。

验证：生产构建通过；统一预览完整浏览器流程通过，覆盖“仅下级／逐级”反复展开、菜单键盘、关闭叉常显、取消删除、当前／非当前／最后一张删除、403 保留、删除响应丢失后幂等重试、恢复、长按跨位移动、非当前图排序、Esc 取消、键盘排序及刷新持久化，并回归原左右分支、连续输入、复制、草稿冲突。测试业务 API 全部使用隔离夹具，没有写正式测试文档。日志 `/tmp/task-text-map-tabs-build-20261108.log`、`/tmp/task-text-map-tabs-preview-20261108.log`；最终截图 `/tmp/text-mindmaps-browser-a9mhxa/`，已检查 `numbered-maps.png`、`tab-drag.png` 对应样式。`git diff --check -- apps/task-management` 通过。

用户确认后，以 `text-mindmaps-sides-20261108-qt3FSK/build-context/` 为冻结基线，仅带入新增 `TextMindMapTabs.vue`、修改的 `TextMindMapWorkspace.vue`、对应浏览器测试、README、AGENTS 和本文，共 6 个文件；本批已仅更新任务前端。未携带其他窗口对普通任务脑图的工作区修改。

### 页签及菜单正式发布记录

- 上海时间 2026-11-08 16:20:59～16:22:09 完成切换及验收。发布目录：`backups/apps/task-management/text-mindmaps-tabs-20261108-YjgU7C/`。
- 前端镜像：`mj_program/task-management-frontend:text-mindmaps-tabs-20261108-v1`，ID `sha256:8d2304fed22b39b6bd926bf76cc774feb01ffa1fd4259e6724b44841a5d590b6`。源码归档及校验见 `source-and-build-inputs.tar.gz`、`source.sha256`，精确差异见 `input-differences.txt`。
- 发布前数据库备份 `task-management.dump` 已通过 `pg_restore --list` 和 SHA-256 校验；没有执行迁移或业务数据整理。回退文件 `rollback.override.yaml` 仅恢复前端。
- 冻结镜像的 24 项结构／布局／拖放单元测试全部通过。候选及正式域名页面完整浏览器流程均通过；业务 API 使用隔离夹具，没有写入生产测试文档。正式页面截图：`/tmp/text-mindmaps-browser-m4aopn/`。
- 正式页面和对应 JS／CSS 返回 200，并与冻结产物字节一致；HTML 禁止缓存，哈希资源长期缓存。健康接口正常，未登录读写返回 401，前后端发布日志无错误标记。
- 容器快照确认仅任务前端被替换，API 后端、后台顺延服务、数据库及其他平台容器身份和启动时间均未改变。候选临时服务已停止，统一预览未重启。
- 证据：`frontend-build-image.log`、`unit-tests.log`、`candidate-browser.log`、`published-browser.log`、`public-verification.log`、`live-log-verification.log`、`deployment-completed.txt`。本发布状态补记只更新工作区文档，不改动已冻结源码归档。

## 已接续的交互调整

1. 纯文本节点允许空白：新增不输入、已有文字清空后，点击外部会提交并保留。Tab／Enter 可连续新增，显式 Esc 仍取消本次编辑。普通任务标题保留原空值处理。
2. 普通操作提醒沿用任务脑图 `TaskNoticeToast`，顶部居中悬浮，自动消失或手动关闭；不挤占画布。保存失败、版本冲突保留可重试的常驻提示。
3. 文本节点右键菜单移除新增子级／同级／父级按钮；Tab／Enter 保留。“删除选中分支”改为“删除”，仍删除选中节点及其全部下级；展开／收起提供“下级／全级”，默认展开只打开一层。
4. 单选节点直接打字会进入编辑、覆盖原文字并保留首字符；双击／F2 继续用于编辑已有内容。中文组合输入已模拟验证，未进行真实输入法人工验收。

## 根节点左右分区拖放

- 拖到根节点时显示左右两半区域，当前位置高亮，分别标注“向左展开／向右展开”。松开后以实际松手位置确定方向；普通节点依旧区分放入下级、同级之前／之后。
- 左半区将整条分支放到根节点左侧，右半区放到右侧。所有递归下级继承分支方向；已有一级分支可直接换边，不再提示“已经位于该节点下面”。
- 多选按整枝移动，父子同时选中只处理一次。移动不创建新节点，保留节点身份和下级关系；根节点不可移动，循环仍禁止。
- 拖入普通节点时，跟随目标所在分支的方向。一级同级排序跟随参照节点所在侧；在左侧分支新增同级／下级继续向左。根节点 Tab 新增默认向右。
- 复制／粘贴和整图复制保留方向，节点 ID 仍全部重新生成。粘到普通节点下时跟随目标分支；粘到根下时保留源分支方向。跨图剪切仍沿用此前限制。
- 两侧独立纵向排布，连线连接节点朝向父级的一侧；左侧分支的展开圆圈放到左侧。负坐标纳入边界计算，适应画布、缩放和平移沿用现有逻辑。
- 方向加入原撤销／重做和自动保存；刷新、切图后恢复。快捷键 `Alt + Shift + ← / →` 可将选中的整枝放到根节点对应侧，快捷键抽屉已说明。

## 存储与版本兼容

仍是一张脑图一条 JSONB 正文，不增加业务任务或数据库表，不需要迁移。旧文档 `schemaVersion: 1` 默认全部向右；首次设置方向升级为版本 2，节点可带 `side: "left" | "right"`。只有根节点直接下级的方向参与布局，递归下级跟随其一级祖先；嵌套节点保存的方向不会抵消父分支方向。

- 后台接受版本 1／2，对方向值严格校验；版本 1 携带方向字段直接拒绝，不能静默丢弃。
- 列表／详情声明 `capabilities.branchSides`。新客户端版本 2 写请求带 `documentSchemaVersion: 2`；旧页面写入版本 2 或试图降级已保存文档会收到 409，避免旧代码擦掉方向。
- 撤销内容时不降级文档版本；旧版本 1 未确认请求继续按原样重试，不因新增客户端字段改变幂等请求摘要。
- 统一预览连接正式 API。发布前后台尚无方向能力时，前端只预览左右布局并保存本地草稿，不提交不兼容写入，明确显示“左右布局暂未启用，调整已保留在本地草稿，服务更新后可重试保存”。本次后台已升级，之前留下的草稿点击重试会重新检查能力并提交。此保护继续保留，不能把本地草稿当作云端保存成功。
- 所有者权限、操作收据、并发版本检查、软删除恢复以及未保存离开保护保持原规则。

## 验证

- 24 项前端结构／布局／拖放单元测试通过：左右换边、父子多选去重、层级继承、同级排序、复制、测量宽度、负坐标边界及原任务向右布局。
- 隔离 SQLite：11 项通过，2 项 PostgreSQL 并发专用测试跳过。隔离 PostgreSQL：13 项全部通过，含方向往返、非法值、版本降级阻止、旧页面写入拒绝、删除恢复、幂等重试与并发。
- 统一预览完整浏览器流程通过：前四项交互、根节点左右提示、真实换边、多选、撤销重做、刷新、整图复制、旧后台草稿保护及升级后重试。
- 原任务脑图 2 项浏览器回归通过：草稿导航保护、框选／Ctrl 多选／拖动及画布位置。
- 前端生产构建通过，`git diff --check -- apps/task-management` 通过。所有业务 API 浏览器测试使用隔离夹具，后端测试库不连接生产网络，没有写入正式业务数据。

日志位于 `/tmp/task-text-map-sides-{units,backend,postgres,preview,regression,build}-20261108.log`。构建 `/tmp/task-text-map-sides-build-20261108/`。最终预览截图 `/tmp/text-mindmaps-browser-I437CK/`，其中 `two-sided-map.png` 展示双侧树，`root-drop-left.png`／`root-drop-right.png` 展示放置区域。

预览入口：<https://oa.hzmaijie.com:4433/__preview/start?app=task-management>，进入“文本脑图”。本次正式前后端已配套发布，方向可保存；统一预览仍保持运行。

## 发布范围

以 `backups/apps/task-management/text-mindmaps-numbering-20261108-91CdaA/build-context/` 为冻结正式基线，选择性覆盖下列文件及本文档，保留工作区其他修改：

- 前端：`App.vue`、`components/TextMindMapWorkspace.vue`、`components/MindMapNode.vue`、`components/MindMapCanvas.vue`、`textMindMap.js`、`textMindMap.test.js`、`treeLayout.js`、`treeLayout.test.js`、`tests/text-mindmaps.browser.test.mjs`。
- 后台：`task_management_api/text_mindmaps.py`、`task_management_api/test_text_mindmaps.py`。
- 文档：App 的 README、AGENTS、`docs/text-mindmaps-2026-11-08.md` 及本文。

前后端需配套发布，优先让后台支持版本 2，再更新前端。无数据库迁移或旧数据重排。回退时不要把已保存的版本 2 正文改写成版本 1；旧后台会拒绝版本 2 保存，新前端也有能力检测保护，应保留新后台兼容能力或完成专门的回退安排。

## 正式发布记录

- 切换及线上验收：2026-11-08 07:51:09～07:52:22 UTC（上海时间 15:51:09～15:52:22）。发布目录：`backups/apps/task-management/text-mindmaps-sides-20261108-qt3FSK/`。
- 基于上一正式冻结目录，仅覆盖上述 15 个源码、测试与文档文件。保留源码归档及 SHA-256；发布前数据库备份通过 `pg_restore --list` 并记录 SHA-256。没有执行数据整理或新增迁移。
- 前端镜像：`mj_program/task-management-frontend:text-mindmaps-sides-20261108-v1`，ID `sha256:7cbde0ace47b29bf717f17e337a6773c1bacdb09c9619596b44ea92ea42f9463`。
- API 后端镜像：`mj_program/task-management-backend:text-mindmaps-sides-20261108-v1`，ID `sha256:f7d289673f49dfa38434e41b5104b225e136ee61fb9e9510eb628609ecbf13a1`。后台顺延服务沿用 `text-mindmaps-20261108-v1`，该服务不处理文本脑图文档，无需更新。
- 冻结版本 24 项前端测试通过，SQLite 11 项通过／2 项 PostgreSQL 专用测试跳过，隔离 PostgreSQL 13 项全部通过，模型检查无变更。候选静态包和正式域名页面均通过完整文本脑图浏览器流程；业务 API 使用隔离夹具，不写生产测试文档。真实数据库保存协议由隔离 PostgreSQL 测试覆盖，未使用真实用户登录态写入生产文档。
- 首次候选验收发现测试在离开空白编辑器、保存尚未结束时立即点回原 tab；原 tab 当时仍是当前文档，因此没有真正切换回来。测试改为等待目标 tab 激活后再返回，业务代码未调整。重新冻结、构建后前端产物字节一致，候选与正式验收通过。首次失败记录保留在 `candidate-browser-before-wait-fix.log`。
- 正式入口、文本入口、相关 JS／CSS 均为 200 且与冻结产物字节一致；HTML 禁止缓存，哈希资源长期缓存。健康接口正常，未登录读写返回 401；运行 API 源码哈希与冻结版本一致，发布期间服务日志无错误标记。
- 容器快照确认仅任务前端、API 后端被替换，顺延服务、数据库和其他平台容器身份及启动时间未变。保留兼容版本 2 的后端；`rollback.override.yaml` 只用于恢复上一前端，避免旧后台破坏已保存方向。候选临时服务及隔离数据库已清理，统一预览未重启。
- 日志：`unit-tests.log`、`backend-tests.log`、`postgres-tests.log`、`candidate-browser.log`、`published-browser.log`、`public-verification.log`、`running-verification.log`；正式页面隔离截图：`/tmp/text-mindmaps-browser-fDL5uc/`。
