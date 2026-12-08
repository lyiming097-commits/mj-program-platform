# 仓储抽屉动态宽度验收

日期：2026-10-23。范围：仓储本地详情抽屉布局；真实业务接口与共享抽屉组件保持现有实现。

## 实现

- `WarehouseDetailDrawer` 继续使用共享 `PlatformDetailDrawer`，只为自身面板挂载仓储尺寸样式，不改变整页遮罩、焦点限制、Escape 或关闭事件。
- `useWarehouseDrawerLayout` 监听当前内容、窗口及导航栏尺寸/样式变化。通过实际导航栏右边界计算可用宽度，向下取整，确保至少留出 7px；面板右侧贴齐视口。
- 普通详情期望 720px；表格提供列宽及最小宽度，嵌入办理表单沿用现有宽版表单的 1180px 内容需求，再计入外层正文边距。最终均受可用宽度限制。
- 只测量当前可见内容；隐藏页签和缓存关联详情被排除。本次打开期间记住已显示内容的最大需求，切换到较窄页签或关联详情时保持宽度，遇到更宽内容才扩展；关闭后重置，不跨次保留。测量不采用已拉伸的百分比表格宽度，避免因自身宽度变化反复扩大。读写合并到动画帧，尺寸不变时不重复写样式。
- 记住的是内容需求而不是受窗口限制后的面板宽度。窗口缩小或导航栏变宽时收紧面板，恢复可用空间后自动还原，即使当前已切换到较窄内容。
- 正文切换增加 160ms 的轻量淡入（透明度 0.72 → 1），关联详情返回复用缓存节点并重新淡入。异步详情及专用表单等实际组件挂载后才开始淡入，避免动画在空容器上提前播放完。外层抽屉头部保持原位；来源页签只切换正文，不等待旧内容退场，不叠放两个可交互视图，也不使用位移或缩放影响表格、滚动和定位。
- 扩宽采用平台 220ms、`cubic-bezier(0.16, 1, 0.3, 1)` 过渡，可用宽度另外约束 `max-width`，避免窗口缩小或导航栏变宽时等待动画收紧。`prefers-reduced-motion: reduce` 下关闭仓储抽屉进入、正文淡入及宽度过渡，直接显示最终界面。
- 窗口及内容变化不重新挂载业务内容。头尾保持固定、正文滚动；名称与说明换行，超宽表格在原容器内滚动。
- 来源、出入库单、库存、盘点、调拨、采购退货及加载/失败界面统一接入；嵌入内容由最外层抽屉管理宽度。
- 本轮不增加拖拽调宽或宽度持久化；居中弹窗、确认框、打印窗口保持既有尺寸。

当前导航栏实际宽度为 216px 时，1440px 窗口的面板上限为 1217px，1024px 窗口上限为 801px；这些数值是测量结果，代码未写死导航栏宽度。

## 验收结果

通过本地 Gateway `127.0.0.1:18081`，使用现有真实管理员会话与 PostgreSQL 数据。浏览器使用 Chromium，操作未使用强制点击。

稳定性修正前，在 1440px 窗口复现来源记录切换到关联入库详情时从 1217px 缩到 822px，返回来源后又展开。先将此路径改为要求保持宽度，确认测试失败后再修改实现。修正后同次打开保持最大需求，关闭后独立打开普通详情仍按自身内容计算；截图等待真实明细加载完成。总览异步详情回归同时等待目标页签、列表加载及明细，并检查面板节点身份，允许首次加载扩宽，不再依靠关闭按钮可见判断加载完成。

切换过渡专项先预热实际采购收货组件，再监听真实浏览器动画；修正前收货切换没有任何正文透明度过渡，新增用例失败。补充回归还发现关联详情组件尚未挂载时动画已开始的问题，改为组件就绪后启动，并人为延迟该组件脚本 350ms，覆盖慢加载情形。修正后验证淡入时长、关联详情淡入、快速来回切换后仅一个可见交互视图，以及动画结束后的透明度恢复。扩宽逐帧采样确认存在中间宽度并保持导航边界；测试只临时追加 DOM 宽度提示，不写业务数据。已具备直接浏览器复现，不使用生产日志、源码二分或额外环境探针。

| 项目 | 1440×960 | 1024×768 | 证据 |
| --- | --- | --- | --- |
| 来源宽表扩展，面板不覆盖导航且右侧贴齐 | 通过 | 通过 | `drawer-layout.spec.js` |
| 采购、委外、生产入库、销售、生产领料表单 | 通过 | 通过 | `source-inline-work.spec.js` |
| 库存、盘点、调拨、实际出库、采购退货 | 通过 | 通过 | `drawer-layout.spec.js` |
| 普通盘点及调拨详情为 720px | 通过 | 通过 | `drawer-layout.spec.js` |
| 打开时连续调整窗口到 1280、1100、1024、1440px | 通过 | 通过 | `drawer-layout.spec.js` |
| 独立改变导航栏实际宽度，保持 7px 边界 | 通过 | 通过 | `drawer-layout.spec.js`，仅修改测试 DOM |
| 隐藏 4000px 内容不影响宽度；来源、办理、记录及关联详情切换保持本次最大需求 | 通过 | 通过 | `drawer-layout.spec.js` |
| 窗口及导航栏恢复后还原宽度；关闭后独立打开较窄详情重新计算 | 通过 | 通过 | `drawer-layout.spec.js`，1440px 下断言重新打开后宽度小于之前来源抽屉 |
| 缩放不更换表单/输入节点，草稿、焦点及正文滚动保留 | 通过 | 通过 | `drawer-layout.spec.js` |
| 遮罩覆盖导航，点击触发关闭保护而非导航 | 通过 | 通过 | `drawer-layout.spec.js` |
| Tab/Shift+Tab、Escape、遮罩及返回后的焦点归还 | 通过 | 通过 | `drawer-layout.spec.js`、`source-inline-work.spec.js` |
| 提交中拒绝离开、失败后保留草稿及历史导航保护 | 通过 | 通过 | `detail-navigation.spec.js` 定向用例 |
| 异步加载/错误重试不重新挂载抽屉 | 通过 | 通过 | `overview-detail-stability.spec.js`、`drawer-layout.spec.js` |
| 固定底部操作栏，无面板或整页横向溢出 | 通过 | 通过 | `drawer-layout.spec.js`、`source-inline-work.spec.js` |
| 收货及关联详情短淡入、快速切换后只保留当前视图，面板及未保存草稿节点保持 | 通过 | 通过 | `drawer-motion.spec.js` |
| 扩宽存在连续中间宽度，收紧不覆盖导航栏 | 通过 | 通过 | `drawer-motion.spec.js`，1440px 下断言中间宽度，1024px 受可用宽度限制 |
| 减少动态效果时无正文淡入，不等待进入或宽度动画 | 通过 | 通过 | `drawer-motion.spec.js` 的 `reduce` 用例 |

布局用例不写业务数据。提交失败用例拦截并返回测试用 503，不提交真实收货。既有来源办理回归仅通过明确的验收初始化命令追加标识数据，办理界面只打开、编辑和取消，没有实际提交出入库。

## 执行命令

```bash
npm --prefix apps/warehouse-management/frontend test
npm --prefix apps/warehouse-management/frontend run build
npm --prefix apps/warehouse-management/frontend run test:e2e -- \
  drawer-motion.spec.js drawer-layout.spec.js source-inline-work.spec.js \
  overview-detail-stability.spec.js detail-navigation.spec.js \
  --grep 'drawer view transitions|source tabs|inventory, count|loading and failed|five source workflows|inline receipt leaves|待处理详情|receiving failure and busy' \
  --reporter=list
python3 scripts/appctl.py check --skip-secrets
git diff --check -- apps/warehouse-management
```

结果：208 项 Node 测试通过，包含 4 项宽度边界测试；20 项浏览器定向回归在同一轮全部通过，其中新增 4 项覆盖切换动画、慢加载及减少动态模式；构建、App 配置检查及差异检查通过。构建仍提示已有 XLSX 依赖 chunk 超过 500kB，本轮未调整依赖。

## 截图

截图保存在本地 `.runtime/browser-results/`，不会进入源码交付包。

- [来源详情 1440px](../.runtime/browser-results/drawer-layout-source-tabs--24442-d-viewport-resize-at-1440px/source-1440.png)、[1024px](../.runtime/browser-results/drawer-layout-source-tabs--323cf-d-viewport-resize-at-1024px/source-1024.png)。
- [关联详情保持宽度 1440px](../.runtime/browser-results/drawer-layout-source-tabs--24442-d-viewport-resize-at-1440px/linked-stable-1440.png)、[1024px](../.runtime/browser-results/drawer-layout-source-tabs--323cf-d-viewport-resize-at-1024px/linked-stable-1024.png)。
- [关闭后重新打开 1440px](../.runtime/browser-results/drawer-layout-source-tabs--24442-d-viewport-resize-at-1440px/reopened-1440.png)、[1024px](../.runtime/browser-results/drawer-layout-source-tabs--323cf-d-viewport-resize-at-1024px/reopened-1024.png)。
- [生产入库表单 1440px](../.runtime/browser-results/source-inline-work-five-so-ef054-within-one-drawer-at-1440px/inbound-生产入库-1440.png)、[1024px](../.runtime/browser-results/source-inline-work-five-so-74740-within-one-drawer-at-1024px/inbound-生产入库-1024.png)。
- [普通盘点详情 1440px](../.runtime/browser-results/drawer-layout-inventory-co-a2a32-and-return-panels-at-1440px/盘点任务详情-1440.png)、[1024px](../.runtime/browser-results/drawer-layout-inventory-co-0064e-and-return-panels-at-1024px/盘点任务详情-1024.png)。
- [库存详情 1440px](../.runtime/browser-results/drawer-layout-inventory-co-a2a32-and-return-panels-at-1440px/库存详情-1440.png)、[1024px](../.runtime/browser-results/drawer-layout-inventory-co-0064e-and-return-panels-at-1024px/库存详情-1024.png)。
- 同目录还保留出库、调拨、退货、错误状态、采购/委外/销售/领料表单及固定底栏截图。
- `drawer-motion-*` 目录保存普通动态及减少动态模式的来源视图截图。用例附加 `motion-samples` JSON 测量数据，启用 HTML/JSON 报告时可查看；上述命令使用列表报告。截图只能证明最终布局，过渡验证以浏览器动画及逐帧采样断言为准。

本次为桌面布局专项，未重新执行所有业务写入、权限或后端测试，也不声明手机端或实体打印验收。
