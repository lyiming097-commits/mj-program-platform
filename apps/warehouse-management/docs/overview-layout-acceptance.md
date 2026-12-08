# 总览工作区重排验收（2026-10-20）

本文件保留各阶段验收结果。当前布局、待办分页与辅助信息默认展开见文末；下方四页签工作区、五条摘要限制和辅助信息默认收起为历史实现。

本轮针对总览信息重复、快捷操作占据右侧整列和辅助摘要分散的问题完成重排。保留平台视觉、7px 间距、统一圆角、公司范围只读规则和既有业务入口；没有新增 API 或改变业务流程。

## 当时结构

- 指标栏保留库存金额、今日入库、今日出库和库龄异常四项。库存金额打开主工作区的库龄分析并选择“全部库存”，库龄异常选择“异常关注”；今日入库和今日出库继续打开当日单据明细。
- 常用操作合并为指标下方的横向按钮条，包含其他入库、其他出库和发起调拨。全部公司下业务写入按钮保持禁用并提示先选择具体公司；看板仅作只读展示，不提供编辑入口。
- 主工作区集中显示“待入库”“待出库”“库存预警”“库龄分析”四个页签，列表和库龄明细在工作区内部滚动，不再把待处理工作与操作入口拆成左右两列。
- 辅助信息合并为一个默认收起面板，内部页签为“仓库占用”“出入库趋势”“最近动态”。展开、页签切换支持鼠标、Enter、Space 和左右方向键；最近动态仍可打开详情并在关闭后恢复焦点。

## 验证结果

- 前端 Node 测试：82 项通过。
- 前端构建通过；XLSX 独立异步包仍有既有的 500kB 体积提示，未通过提高警告阈值规避。
- Gateway Chromium 定向回归：3 项通过（既有指标/当日详情回归，以及 1440×960、1024×768 两个总览布局用例）。覆盖四个指标联动、主工作区页签、辅助信息折叠和键盘操作、全部公司只读、横向溢出和无业务写请求。
- 平台检查（跳过 Secret）及仓储范围 `git diff --check` 通过。

截图证据保存在 `.runtime/overview-compact/optimized-1440.png` 和 `.runtime/overview-compact/optimized-1024.png`；此前 `default-*`、`analysis-*`、`support-*` 文件保留为上一版布局的历史证据。

本次为总览专项验收，不代表重新执行全部业务浏览器套件；实体打印机和纸张输出也不属于本轮验证范围。

## 区块标题与操作说明补齐（2026-10-20）

保留上述排列，恢复可见的区域名称和操作引导，不恢复页面顶部大标题，不新增业务功能。

| 区域 | 展示与启用条件 | 验收结果 |
| --- | --- | --- |
| 快捷操作 | 显示区块标题及原有按钮用途；全部公司显示“当前为全部公司，只能查看；请选择具体公司后办理业务” | 全部公司按钮禁用，具体公司按钮可用，未触发业务写入 |
| 待处理工作 | 待入库、待出库、库存预警显示对应点击说明；全部公司不提示直接办理 | 页签说明正确切换，键盘左右键及 Enter 保持可用 |
| 库存分析 | 库龄页签将区块标题切换为“库存分析”，说明随公司只读范围变化 | 库存金额进入全部库存，库龄异常进入异常关注 |
| 指标卡片 | 四项内置指标显示点击去向，并作为辅助技术可读取的描述 | 今日入库、今日出库仍打开当日明细，Escape 与焦点归还通过 |
| 辅助信息 | 默认收起时显示“仓库占用、近7日出入库趋势、最近动态”；展开后显示当前页签口径 | 折叠、展开与三项页签说明均通过 |
| 空状态 | 分别显示暂无待入库单据、暂无待出库单据、暂无库存预警 | 浏览器隔离响应下逐项验证通过，不新增或清理数据库记录 |

本次检查结果：前端测试 **82/82**，构建通过；Gateway Chromium 总览定向回归 **5/5**，覆盖 **1440×960、1024×768**。前3项使用真实业务读取（既有指标用例及两种尺寸布局）；另2项仅在浏览器替换入库、出库、库存余额列表响应以稳定验证空状态，公司与配置仍来自真实 API。所有用例均断言没有仓储业务写请求；无整页横向溢出。平台检查（跳过 Secret）及仓储范围差异检查通过。构建仍有既有 XLSX 独立异步包 500.06kB 提示。

复现命令（前端目录）：

```bash
npx playwright test tests/browser/overview-layout.spec.js tests/browser/entries.spec.js --grep overview --reporter=list
```

截图保存在仓储 `.runtime/overview-guidance/`：`default-1440.png`、`default-1024.png` 为真实数据默认界面；`analysis-*`、`support-*` 为分析及辅助信息界面；`company-empty-*` 为浏览器隔离空列表响应的具体公司界面。此前 `.runtime/overview-compact/` 保留为历史布局证据。本轮未执行全业务套件，不包含实体打印验证。

## 出入库趋势显示修复（2026-10-20）

组件拆分后，图表样式仍位于父页面的 scoped CSS 中，无法匹配辅助信息子组件内的柱条。浏览器复现时 14 根柱条均为宽高 0、透明背景。将图表、柱条、日期和图例样式归入 `overview-support.css`，删除父页面失效的图表规则；柱高按真实单据数比例计算，零单据高度为 0，不再强制显示 4% 的短柱。保留原有数据口径与公司范围，不修改 API 或数据库。

- 新增 `tests/browser/overview-trend.spec.js`，在真实页面及响应适配链路上固定仓储 GET 响应，验证两种桌面尺寸的 7 天日期、14 根柱条、8:4 高度比例、零值、基线、图例颜色和无横向溢出。修复前两项均因柱条不可见而失败；修复后 **2/2 通过**。
- 真实 API 页面另行在 **1440×960、1024×768** 下验证柱宽、颜色及无横向溢出，保存 `live-1440.png`、`live-1024.png`；未新增或清理业务数据。
- 既有总览指标、布局及说明定向回归 **5 项通过**；新增图表用例在单独一轮通过。运行期间真实读取接口曾出现间歇性超时，图表自动回归采用固定读取响应以独立验证渲染，不将它视为后端负载验收。
- 前端测试 **82/82**、构建、平台检查（跳过 Secret）及仓储范围差异检查通过；构建保留既有 XLSX 异步包体积提示。

复现回归命令（前端目录）：

```bash
npx playwright test tests/browser/overview-trend.spec.js --reporter=list
```

截图保存在 `.runtime/overview-trend/`：`trend-1440.png`、`trend-1024.png` 为固定响应的回归证据，`live-*` 为真实数据截图。此前试验产生的 `empty-*` 属于过程记录，不作为本轮最终验收截图。

## 待处理工作与库存分析拆分（2026-10-22）

总览调整为“指标栏 → 快捷操作 → 待处理工作 → 库存分析 → 辅助信息”。待处理工作与库存分析上下独立、默认展开，两区等宽且间距为 7px；辅助信息继续默认收起。

待办组件仅负责待入库、待出库和库存预警，固定显示“待处理工作”标题。新增独立的库存分析容器，复用原库龄分析组件、真实分页接口和库存操作，默认选择全部库存，不重复展示顶部指标。分析样式归入该容器，移除旧工作区中的分析样式及原先整块 360px 最小高度约束。待办按视口高度保持紧凑，分析区域保留完整的工具栏、内部滚动表格和分页；空间不足时只在总览工作区纵向滚动。

| 验证项 | 实际结果与证据 |
| --- | --- |
| 两区结构与默认状态 | 1440×960、1024×768 下两个标题同时存在，待办只有三个页签，分析有四个模式、默认全部库存；实测两区宽度相同、间距 7px |
| 指标联动与键盘 | 库存金额定位至全部库存，库龄异常定位至异常关注；不改变当前待办页签，焦点留在指标按钮；待办方向键在三个页签内循环 |
| 分析筛选与分页 | 真实 API 下无匹配搜索、清空、每页 20 条及第二页均可用；分析表格水平和垂直滚动限制在内部，总览无整页横向溢出 |
| 详情返回与公司范围 | 从待出库打开真实出库单，Escape 关闭后恢复行焦点；具体公司与全部公司切换后说明和数据加载正常，汇总库存操作保持禁用 |
| 既有入口 | 今日入库、今日出库明细及关联详情、辅助信息折叠和趋势显示回归通过 |
| 空状态 | 仅替换浏览器中的总览 GET 响应验证三个待办空状态，库存分析仍独立显示 |

最终验证：前端测试 **146/146**，构建通过；Gateway Chromium 总览定向回归同轮 **9/9**，包含六项布局、筛选分页及公司范围用例、一项覆盖两种尺寸的指标与当日详情用例、两项趋势用例。所有用例均断言没有仓储业务写请求，未新增、推进或清理开发业务数据。仓储范围 `git diff --check` 通过。构建仍保留既有 XLSX 独立异步包 500.06kB 提示；本次未执行后端及全部业务浏览器套件。

复现命令：

```bash
npm --prefix apps/warehouse-management/frontend test
npm --prefix apps/warehouse-management/frontend run build
cd apps/warehouse-management/frontend
npx playwright test tests/browser/overview-layout.spec.js tests/browser/overview-trend.spec.js tests/browser/entries.spec.js --grep overview --reporter=list
```

截图保存至仓储 `.runtime/overview-sections/`：`default-*` 展示两区上下排列；`analysis-*` 展示指标进入异常关注；`pagination-*` 为分页和公司切换回归后的分析区；`company-empty-*` 为隔离待办空状态；`support-*` 展示辅助信息展开。后缀分别为 `1440` 和 `1024`。已检查两种尺寸的总览截图及分析区截图，窄窗口下向下滚动可访问完整分析内容与辅助信息。

## 库存分析视口扩大（2026-10-22）

拆分后的分析卡片仍使用 360px 的 flex 基准高度，扣除标题、工具栏及分页后，表格仅剩约 184–193px；真实数据中完整可见的明细只有一行。原回归只断言表格高度超过 100px，未发现实际阅读空间不足。

分析区改为随视口高度扩展，flex 基准采用 `clamp(560px, 85vh, 840px)`，禁止被相邻区块压缩。保留原行高、长文本换行、筛选、分页及内部横纵滚动；待办仍为独立紧凑区块，指标点击定位至分析区并保留原焦点。

新增两种桌面尺寸的浏览器视口检查，以真实明细与表头、滚动区域及窗口的交集计算完整可见行数。修复前运行下列命令，两项均因完整可见行数为 1 而失败；修复后在 1440×960 下至少显示 8 行、1024×768 下至少显示 6 行，通过同一检查。

```bash
# 在 frontend 目录运行
npx playwright test tests/browser/overview-layout.spec.js --grep 'readable table viewport' --reporter=list
```

最终沿用上一节完整总览复现命令，浏览器专项同轮 **11/11**，前端测试 **146/146**，构建及仓储范围 `git diff --check` 通过。既有 XLSX 异步包体积提示仍存在。本轮未修改后端或数据库，浏览器用例未产生仓储业务写请求。

当前截图已更新至 `.runtime/overview-sections/`；`viewport-1440.png`、`viewport-1024.png` 为指标定位后扩大分析视口的证据，浏览器报告包含 `analysis-viewport` 几何测量附件。两种尺寸均已人工检查截图。

## 待处理工作视口扩大（2026-10-22）

待办区原视口为 `clamp(220px, 28vh, 280px)`，在 1024×768 下只能显示少量记录。现调整为 `clamp(320px, 38vh, 360px)`：1440×960 实际为 360px，1024×768 实际为 320px；两种尺寸均至少完整显示 4 行待办。空间受限时待办列表继续在区块内部纵向滚动。未改待办内容、页签、行高、库存分析高度或业务行为。

浏览器回归通过 **11/11**，覆盖上述两种桌面尺寸、待办可见行数及内部滚动、库存分析筛选/分页/公司范围、指标联动、趋势和详情入口；前端测试 **154/154**，构建通过。构建仍有既有 XLSX 异步包 500.06kB 体积提示。截图保存在 `.runtime/overview-sections/pending-1440.png`、`pending-1024.png`；检查无整页横向溢出。仓储范围 `git diff --check` 在本次验收后执行。

## 待处理工作取消五条限制（2026-10-23）

待入库、待出库和库存预警均改用完整结果总数与服务端分页，默认每页 50 条，可选 20、50、100 条。总数分别按未完成实际入库单、未完成实际出库单及低于安全线的库存余额记录统计；未生成实际单据的来源、独立领料、采购退货、盘点和调拨不在本次新增分类范围内。

现有 `GET overview` 增加 `section=pending`、`kind=inbound|outbound|alerts` 分支，接受公司、仓库和分页参数，使用现有分页封装；计数覆盖完整范围，只序列化当前页，不重算指标和趋势。入库、出库按真实 ID 倒序，预警按真实 ID 升序。响应复用既有单据和库存字段，补充 `resource` 与类型加真实 ID 组成的 `recordKey`。原总览摘要字段保留兼容，当前待办界面不再消费五条摘要或从实体缓存推导队列。

分页与三个页签同排，区块继续使用 `clamp(320px, 38vh, 360px)`。只加载当前页签，页签独立保留页码、每页条数和内部滚动位置；翻页滚动至顶部，关闭详情回到原行与焦点。公司或身份变化清空旧队列；请求去重与过期响应保护沿用现有查询机制。加载失败保留最后成功页及页码，错误与重试入口在滚动区顶部保持可见，重试沿用失败目标。相关办理刷新活动队列并失效隐藏队列，末页清空自动回到有效页；成功但刷新失败继续沿用明确的重新加载提示。

| 验证项 | 结果与证据 |
| --- | --- |
| 后端完整范围与分页 | 独立 PostgreSQL 中验证入库、出库各 53 条、预警 23 条，分页无遗漏或重复，已完成单据排除；覆盖默认 50 条、末页、空结果、公司和仓库范围、非法参数及仅投影当前页 |
| 真实调用链与缓存 | 前端专项 25/25，覆盖 Gateway、响应适配、分页去重、失败保留原页及目标重试、公司与身份重置、同 ID 不同类型、详情不改变队列、办理刷新与末页回退 |
| 布局与可达性 | 两种尺寸下区块高度分别为 360px、320px，至少完整显示 4 行；分页与页签同排，内部滚动及整页宽度正常；截图已人工检查 |
| 浏览器分页与错误 | 以真实 API 记录为基础，仅替换浏览器 GET 响应构造 103/61/25 条队列，验证大于五条、跨页及末页、每页条数、独立页签、滚动、错误可见与重试、空状态、公司切换及晚到响应 |
| 真实详情与原入口 | 真实 Gateway 查询验证三类详情、加载延迟、失败重试、Escape 与焦点恢复；原指标、今日单据、分析区、辅助信息及趋势一并通过 |

最终结果：前端全量 **177/177**；独立 PostgreSQL 定向 **22/22**（`test_overview_pending`、`test_overview_aging`、`test_paged_workspace`）；总览浏览器专项同轮 **21/21**，覆盖 **1440×960、1024×768**。前端构建通过，保留既有 XLSX 独立包 500.06kB 提示。平台检查验证 21 个 App（跳过 Secret），仓储范围差异检查通过。浏览器查看、分页、重试和关闭未产生仓储业务写请求；公司切换测试拦截偏好保存，未新增或清理开发业务数据。后端测试仅写入独立 `test_warehouse_overview_pending` 测试库，完成后由测试运行器销毁。

浏览器整轮报告为 `.runtime/overview-pending-final-20261023/report/index.html`，截图及几何附件在同目录的 `results/`；`pending-1440.png`、`pending-1024.png` 展示紧凑分页，`pending-empty-*` 展示明确的空状态。原真实数据总览截图同时更新在 `.runtime/overview-sections/`。过程中出现的开发服务热重载中断及旧用例未等待异步分页的问题已核对，最终整轮结果为上述 21 项通过，不以定向补跑代替。

复现命令：

```bash
npm --prefix apps/warehouse-management/frontend test
npm --prefix apps/warehouse-management/frontend run build
docker exec -e RUN_MIGRATIONS=0 -e COLLECT_STATIC=0 \
  -e WAREHOUSE_TEST_DB_NAME=test_warehouse_overview_pending \
  mj_warehouse_management_backend /entrypoint.sh python manage.py test \
  warehouse_management_api.tests.test_overview_pending \
  warehouse_management_api.tests.test_overview_aging \
  warehouse_management_api.tests.test_paged_workspace \
  --settings=mj_backend.test_settings --noinput
cd apps/warehouse-management/frontend
PLAYWRIGHT_HTML_OUTPUT_DIR=../.runtime/overview-pending-final-20261023/report \
npx playwright test tests/browser/overview-pending.spec.js \
  tests/browser/overview-layout.spec.js tests/browser/overview-trend.spec.js \
  tests/browser/overview-detail-stability.spec.js tests/browser/entries.spec.js \
  --grep 'overview|pending|company switches|待处理|inventory analysis' \
  --reporter=list,html --output=../.runtime/overview-pending-final-20261023/results
```

本轮新增实现须随仓储源码交付：`operations/selectors/pending.py`、`tests/test_overview_pending.py`（后端），`src/data/overviewPending.js`、`tests/overview-pending.test.js`、`tests/browser/overview-pending.spec.js`（前端）。`.runtime/` 报告和截图属于本地证据，不包含在源码交付中。本轮没有数据库迁移、提交或部署，未重新执行全部后端或全部业务浏览器套件。

## 辅助信息默认展开（2026-10-26）

首次进入、刷新及离开总览后重新进入时，辅助信息默认展开并显示“仓库占用”。手动折叠、展开和三个页签继续可用，不使用浏览器存储。

面板接收当前 `companyId`，立即监听展开状态、页签与公司范围，通过现有 `need-details` 事件读取占用或动态；趋势继续消费总览统计。总览在公司加载时会被重新挂载，因此只在当前总览页面期间由 App 保留辅助信息的展开状态和页签，不保留旧公司的明细。展开时切换公司读取当前页签，收起时延至重新展开；离开总览和刷新清除此临时状态。已有成功明细在同一页面内复用，错误提供重试，晚到请求不能覆盖新公司或新页签。

窄屏回归还复现了库存分析宽表中绝对定位的无障碍说明越过滚动区的问题：关闭今日出库详情后文档宽度可从 1024px 变为 1310px。仅为总览分析表格建立局部定位容器后恢复为 1024px。仓库占用百分比去除服务端十进制尾零，避免类似 `72.000000%` 被固定宽度截断；未改变卡片布局、7px 间距、其他区块展开状态或业务数据。

新增 `tests/browser/overview-support.spec.js`，覆盖自动读取、刷新默认值、折叠后缓存复用、三页签、展开及折叠时的公司切换、趋势无需额外明细请求、离开总览后恢复默认、失败重试及旧公司晚到响应。新增用例在真实 Auth/Gateway 页面中隔离仓储响应与偏好保存，不写入开发业务数据；现有布局、趋势和时间测试同步移除先展开辅助信息的前提。

最终相关浏览器回归同轮 **20/20 通过**，覆盖 **1440×960、1024×768**，时间用例同时覆盖上海及洛杉矶浏览器时区。包含真实业务只读查询、总览指标与今日单据详情、布局及内部滚动，以及隔离响应的辅助信息、趋势与空状态用例；未使用强制点击。前端测试 **225/225 通过**，构建通过，保留既有 XLSX 包体积提示；平台检查验证 21 个 App（跳过 Secret），仓储范围 `git diff --check` 通过。

浏览器使用固定构建的本地预览，避开并行开发时的 Vite 热更新；登录和 API 仍通过本地 Gateway。最终报告为 `.runtime/overview-support-final/report/index.html`，原始截图与附件在同目录 `results/`。`.runtime/overview-support/default-1440.png`、`default-1024.png` 展示隔离响应下默认展开的仓库占用；`live-default-*` 为两种尺寸的真实占用数据截图，`company-*` 展示切换范围后的当前页签。真实数据布局截图更新至 `.runtime/overview-sections/`，已检查默认总览与 1024px 辅助信息截图，内容可滚动访问且无整页横向溢出。

复现命令（前端目录，先测试并构建）：

```bash
npm test
npm run build
```

然后在另一终端运行 `npm exec -- vite preview --host 127.0.0.1 --port 18173 --strictPort`，再执行浏览器回归：

```bash
WAREHOUSE_E2E_PREVIEW_URL=http://127.0.0.1:18173 \
PLAYWRIGHT_HTML_OUTPUT_DIR=../.runtime/overview-support-final/report \
npx playwright test tests/browser/overview-support.spec.js \
  tests/browser/overview-layout.spec.js tests/browser/overview-trend.spec.js \
  tests/browser/date-time.spec.js tests/browser/entries.spec.js \
  --grep 'overview|Beijing list|inventory analysis' \
  --output=../.runtime/overview-support-final/results --reporter=list,html
```

本轮未新增后端接口、迁移或业务写操作，没有执行全部后端、全部业务浏览器套件、实体打印或生产部署。
