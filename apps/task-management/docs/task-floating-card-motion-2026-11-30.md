# 非脑图卡片展开收起动画

2026-11-30，按用户两次截图反馈修复任务池、列表、详情、时间看板及交办看板的悬停操作区。统一预览已更新，尚未正式部署。

## 后续：当前悬停任务优先

相邻卡片切换时，旧卡片仍处于200ms离开宽限或220ms收起动画，顶层按钮会覆盖下一张卡片标题；新卡片外框的上半部透明，单独提高其外框层级不能遮住旧按钮。共用组件改为仅在展开期间监听任务区域移入：进入另一张任务正文时立即清除旧计时和浮层，包含没有动作按钮的任务；移入自己的按钮区保持打开，移到空白处仍按原延迟连续收起。收起及卸载均移除监听，不改变卡片尺寸、业务事件、权限或触摸行为。

新增相邻任务回归在修改前复现任务池和列表的旧浮层残留。修复后已有21项检查通过；新用例首轮因列表第二张任务被测试容器裁剪、模拟时钟初始帧不足而失败，调整夹具高度和等待两帧后3项测试计数通过，分别覆盖宽限与收起过程中的立即让位、当前标题可点击、旧计时不影响新卡片及尺寸稳定。无需改动生产布局；最终专项证据 `/tmp/task-card-drawer-boundaries-1MtrZt/`、`/tmp/task-card-drawer-boundaries-ueV1vv/`。

统一预览的任务池和真实列表再次核对通过，包括无操作按钮的任务，截图已目视检查。证据 `/tmp/task-hover-priority-preview-gPH9br/`，页面异常及业务API请求均为0。显式 `server.env.docker` 构建通过，产物 `/tmp/task-hover-priority-build-20261130`；未正式部署，未写生产数据。

## 最新：恢复悬停展开收起

用户随后要求与脑图任务节点相同，覆盖下方常驻展开与30%透明度规则。任务池与公司／部门列表恢复默认收起，悬停整张任务卡片即可展开，离开卡片及按钮区0.2秒后开始收起；内部移动和日期编辑沿用共用节点的原保护。展开按钮使用完整不透明度，主操作及权限保持。移除 `alwaysExpanded`／`expandedCardActions` 的参数、媒体监听与常驻布局样式，不保留未使用分支；保留最初的同名祖先选择器修复和连续动画。

统一预览核对任务池与真实列表组件：默认收起、正文悬停展开、按钮100%不透明度、卡片与按钮区间移动不收回、离开后收起以及布局稳定均通过。截图已目视检查，页面异常和业务API请求均为0，证据 `/tmp/task-hover-restored-preview-NGqAAM/`。显式 `server.env.docker` 构建通过，产物 `/tmp/task-hover-restore-build-20261130`，未替换正式资源、未写生产数据。

对应现有浏览器回归按最终交互更新，23项通过：六类卡片连续展开／收回、内部移动、200ms离开宽限、快速移入移出、实际任务池默认收起、浮层让位／裁剪／位置追踪、动作权限和颜色。回归证据包括 `/tmp/task-card-acceptance-hTUuBd/`、`/tmp/task-card-return-colours-8mYHwp/`、`/tmp/task-card-drawer-boundaries-Es4QSC/`、`/tmp/task-card-drawer-boundaries-sBulBS/` 及 `/tmp/task-pool-card-actions-koZtAF/`。

## 后续：第二行按钮透明度

任务池与公司／部门列表常驻展开的第二行按钮默认30%不透明度，悬停操作行时立即恢复100%，移开后恢复30%；键盘焦点进入按钮时也保持100%。在共用 `TaskCardDrawer` 常驻变体统一处理，不增加动画延时，第一行主操作与卡片尺寸保持。沿用原禁用门控，触摸端与其他悬停抽屉保持原行为。

统一预览中两类真实组件的默认、悬停、移开、聚焦、失焦及布局稳定性核对通过，主操作不透明度仍为100%。截图已目视检查，页面异常和业务API请求均为0，证据 `/tmp/task-secondary-opacity-preview-Hz7MVP/`。显式 `server.env.docker` 构建通过，产物 `/tmp/task-secondary-opacity-build-20261130`；未替换正式资源，未写生产数据。

## 后续：列表模式默认展开

用户再次圈定公司／部门任务列表中的卡片，要求与任务池一致。`TaskOutgoingBoard` 仅在 `viewList` 模式向共用 `MindMapNode` 传入 `expandedCardActions`，复用上一轮常驻变体，无新增布局数值或独立卡片。卡片正文保持全宽，操作区在正文下方参与自然排版，鼠标移出不收回，也不覆盖下一条任务；沿用既有动作权限、日期编辑、筛选与滚动，其他模式和触摸端保持原行为。这覆盖下文“列表保留悬停动画”的旧范围描述。

显式 `server.env.docker` 构建通过，验证产物 `/tmp/task-view-expanded-build-20261130`，未替换正式资源。统一预览真实组件夹具核对长标题和4个操作按钮，按钮完整包含在卡片内、位于正文下方，移入移出不改变尺寸；截图 `/tmp/task-list-expanded-preview-g5aFzr/list-expanded.png` 已目视检查，页面异常和业务API请求均为0。自动化仅接管预览HMR握手及模拟／阻断业务API，不修改生产业务数据。

浏览器回归覆盖卡片操作、边界、阶段颜色和公司／部门真实列表：41项中39项首轮通过；另外两项复验通过。一项原测试仍要求列表存在浮层绘制外框，已改为检查常驻卡片自身的同色边框；另一项完成所有业务断言后因页面切换取消一条CSS请求而失败，测试和应用源码不变原样复跑通过。最终配色证据 `/tmp/task-card-return-colours-Ua7Yb2/`、公司／部门列表证据 `/tmp/task-view-board-browser-bueo34/`，卡片操作18项证据 `/tmp/task-card-actions-YLErvk/`；没有重跑已通过且未再修改的检查。

## 后续：任务池默认展开

用户随后圈定右侧任务池，要求取消这里的收起效果。此要求覆盖下文桌面任务池的悬停动画规则；列表、详情、看板及普通脑图保持原交互。

`TaskPoolPanel` 向共用节点传入常驻操作区选项，复用 `TaskCardDrawer` 的常驻变体和 `TaskCardActionButton`，按钮始终排在完整正文下方，自然撑开卡片高度。常驻模式不进入浏览器顶层、不启动悬停计时或位置跟踪；卡片自身的底色、边框、标题、来源、权限、忙碌／只读门控和流程事件沿用原实现。个人、部门任务池共用同一入口。仅桌面鼠标模式启用，触摸端保留原行为，普通脑图不附加媒体变化监听。

验证：原21项动画／边界／任务池门控检查通过；目视核对发现常驻按钮需单独占正文下方一行，补充布局选择器和对应断言后，最终任务池布局与门控2项专项复验通过。三张卡片默认可操作、移出后保持展开、按钮完整位于正文下方且不越过各自边界、相邻卡片不重叠、悬停不改变尺寸均已核对。最终构建显式使用 `server.env.docker`，产物 `/tmp/task-pool-expanded-final-build-20261130`，保留已有分块提示；未替换正式资源。最终专项证据 `/tmp/task-card-drawer-boundaries-30LS4Z/` 与 `/tmp/task-pool-card-actions-fdkhqz/`。

统一预览的真实组件隔离夹具检查通过：桌面3张卡片常驻、390px触摸上下文仍使用原浮层方式，截图 `/tmp/task-pool-preview-expanded-ROBcv7/pool-expanded.png` 已目视核对。未发业务API请求，无生产数据写入。预览开发服务器产生2条 `WebSocket closed without opened.` 热更新连接消息，首次全错误断言因此失败；最终保留原客户端，单独记录这两条HMR消息，其余页面异常为0。

## 原因与修复

共用 `TaskCardDrawer.vue` 原使用 `.is-open .mind-task-acceptance-drawer` 控制按钮位置。真实 `TaskPoolPanel` 的外层也有 `is-open`，导致按钮在卡片未展开时已处于终点位置；悬停只触发外框高度动画，按钮没有transform过渡。此前独立卡片夹具没有同名外层，因此常规动画检查未发现。已收窄选择器，要求卡片自己的popover为打开状态，不能借用任意祖先的状态。

桌面浮动卡片另外沿用220ms时长，改用 `cubic-bezier(0.2, 0, 0.2, 1)`，使短距离滑动更连贯；旧曲线在前55ms已走完约82.5%，新曲线约44.8%。单框高度与按钮位移使用同一时长及曲线，打开／收回均连续。普通脑图及触摸端曲线保持原样，0.2秒离开宽限、快速返回、模态让位、编辑门控、权限及减少动态效果偏好保持。卡片和邻居的布局不因展开改变。

运行代码相对 `task-regression-20261127-v1` 仅为上述共用组件的CSS；没有修改后端、配色、按钮业务或工作台。实现遵循平台与前端UI规范，在共用组件统一处理同类表面，未为每个页面分别打补丁。

## 验证

- 新增回归先在旧实现上失败：六类卡片第一段移动过急；真实任务池首次悬停仅出现height动画、缺transform动画。
- `task-card-drawer-boundaries.browser.test.mjs` 与 `task-pool-card-actions.browser.test.mjs` 合计21项测试计数通过，覆盖首次及多次打开、完整收回、六类卡片的外框／按钮同步中间帧、布局不移位、快速进出与收起中返回、200ms宽限、模态让位、跨窗裁剪、位置变化及忙碌／只读门控。减少动态效果时不运行动画。
- 统一预览 `http://127.0.0.1:22000/task-management/` 的18项卡片动作检查通过。首次管理员分配框Esc用例有模拟时钟时序超时，保持源码和断言不变原样复跑全部通过；无业务错误或意外请求。失败证据 `/tmp/task-card-actions-njfnI0/`，通过证据 `/tmp/task-card-actions-SZgvUF/`。
- 真实任务池夹具暂停在55ms核对：外框与按钮均存在220ms过渡，按钮尚未到终点；截图已目视检查。证据 `/tmp/task-drawer-motion-20261130-CvWCai/`，包含 `pool-slide-quarter.png`、`pool-open.png`、`pool-closed.png` 及 `motion.json`。所有业务API模拟或阻断，无生产数据写入。
- 使用 `scripts/frontend-release.py build --app task-management --env-file server.env.docker --source-root /usr/local/mj_program_platform --out-dir /tmp/task-drawer-motion-build-20261130` 验证构建通过，保留既有分块提示。输出仅用于验证，未替换生产资源。

后续正式发布需从正式冻结源码仅合入本次已审定变化，保持工作台及共享基线；继续遵守用户明确要求后才部署的约定。
