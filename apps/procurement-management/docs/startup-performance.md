# 首页启动性能排查

日期：2026-11-09。范围：采购 App；开发入口 `http://127.0.0.1:18081/procurement-management/`。

## 复现与原因

隔离 Chromium 上下文使用开发登录打开首页，以流程节点及采购操作出现、且“正在加载采购后台…”消失为完成条件。最初复现约 8.1 秒；HTML 本身约 5 毫秒返回，等待主要发生在业务数据读取。

首页等待来源、任务、采购单、物料目录、BOM、库存等资源全部读取完成。采购单与来源单列表逐条查询关联数据，保存的 BOM 还带有重复的产品档案原始快照；物料目录共有 3,113 条、32 页，原先按页串行读取。并发启动时，这些读取、JSON 序列化及库存汇总共同增加等待。

## 改动

- 来源单、采购单及保存的 BOM 按当前已授权分页批量准备关联数据；列表继续使用原有详情投影，保留账套、岗位、合并单历史和仓储回执范围。
- 采购设置只在一次 GET 读取范围内复用，不增加跨请求或跨身份缓存；写入仍使用新读取的对象。
- `GET /bom-runs?projection=workbench` 省略运行级 `bomSourceSnapshot` 和行级 `sourceSnapshot`。数量、层级、库存快照、工艺、分流及关联草稿保留。普通列表、单条详情和写入回包继续提供完整内容，打开 BOM 仍使用原有按任务读取逻辑。
- 前端首次加载使用工作台 BOM 投影。分页首屏返回后，后续页最多四路并发，按原分页顺序合并；任一页失败时不把部分结果当作完整数据。

## 开发库测量

使用采购 PostgreSQL 的只读事务统计真实列表视图，未写入或清理开发业务单据：

| 读取 | 修复前 SQL 次数 | 修复后 SQL 次数 |
| --- | ---: | ---: |
| 采购单第一页，100 条 | 1,405 | 16 |
| 来源单，73 条 | 222 | 6 |
| 保存的 BOM，29 条 | 177 | 8 |

BOM HTTP 响应由 6,827,249 字节降到 3,118,207 字节。最终在已运行的 Vite 开发服务中使用三个全新浏览器上下文，首屏分别为 4,695、5,181、4,949 毫秒，均无页面脚本错误。这些是本机开发网关结果，不是生产环境 SLA。

首页仍等待完整工作台数据；并发启动时仓储汇总约 3.0–3.5 秒，开发模块加载约 1.3 秒，仍是剩余耗时。此次没有改变库存实时读取、库存校验或操作权限。

## 回归

后端相关测试共 81 项，80 项通过、1 项 PostgreSQL 专项在 SQLite 下跳过；前端相关 27 项测试通过。专项覆盖分页查询预算、与单条详情的一致性、合并历史与可见范围、原型历史展示、最新仓储回执、BOM 精简字段、分页乱序及读取失败。

```bash
.local/venvs/procurement-management/bin/python apps/procurement-management/backend/manage.py test \
  procurement_management_api.business_tests.test_home_read_performance \
  procurement_management_api.business_tests.test_purchases \
  procurement_management_api.business_tests.test_purchase_merge \
  procurement_management_api.business_tests.test_bom_inventory \
  procurement_management_api.business_tests.test_prototype_seed \
  procurement_management_api.business_tests.test_task_read_performance \
  procurement_management_api.business_tests.test_access --noinput

node --test apps/procurement-management/frontend/tests/procurement-gateway.test.js \
  apps/procurement-management/frontend/tests/command-refresh.test.js \
  apps/procurement-management/frontend/tests/preparation-refresh.test.js

npm --prefix apps/procurement-management/frontend run build
.local/venvs/procurement-management/bin/python apps/procurement-management/backend/manage.py check
```

测试使用隔离数据库，数据由测试框架清理。无数据库模型或迁移变更，未部署。

真实开发入口已检查流程节点打开任务详情、切换进度视图，以及 1440×900、390×844 下刷新加载和页面无横向溢出，页面脚本错误为零。Django check 和前端构建通过；构建仍提示既有主包超过 500 kB，后续可单独优化模块拆分。

## 第二轮优化

同日继续以第一轮结果为基线。重新建立三个独立浏览器上下文，首屏分别为 4,863、4,635、4,995 毫秒。

本轮进一步定位到采购侧仓储库存落库与前端静态依赖：

- 仓储 HTTP 读取约 55 毫秒，但采购侧处理 63 个物料、38 个库存位置执行了 282 次 SQL。已对现存库存事实和安全库存参数批量加锁、比较及更新；内容不变时只批量推进读取时间，有变化时保留原版本递增规则。新记录继续使用唯一键及 `get_or_create` 处理首次读取的并发冲突。
- 库存汇总只读取本次仓储响应涉及的采购物料，不再加载整个 3,113 条物料目录用于匹配。相同真实 PostgreSQL 场景，SQL 从 282 次降到 21 次；带 cProfile 的采购侧处理耗时从约 607 毫秒降到 93 毫秒。剖析使用外层事务回滚，没有留下验收单据。
- 设置、BOM 管理、采购计划、库存工作台，以及任务详情、合同、上传、消息等浮层按需下载；关闭的浮层不再提前挂载。保留原有 URL、导航守卫、表单校验及手机布局。
- 空运行状态与原型测试工厂分开；需求表单直接响应当前后台物料目录，不再依赖全局物料数组和逐次状态更新时的目录重建。供应商历史辅助函数改为显式接收历史输入，原型历史只由测试工厂提供，真实供货推荐仍走原有后端接口。运行入口不再导入 `procurement-fixtures.js`、`prototype-data.js`、`sourcing-data.js` 及约 1 MB 的原型快照。

生产构建主入口从第一轮约 2.55 MB、gzip 512 KB，降到 536.07 KB、gzip 167.67 KB。Vite 仍提示主包超过 500 KB。本轮没有提前把不完整数据标记为可操作，首页仍等待完整工作台数据，库存继续实时读取。

最终停止其他浏览器验收后，三个全新上下文首屏分别为 **3,789、3,606、3,439 毫秒**，平均由本轮基线 4,831 毫秒降到 3,611 毫秒，约缩短 **25%**。三次均只有一轮 `access/me` 启动，首个采购请求在 528–648 毫秒发出，页面脚本错误为零，均通过显式设置的 4,500 毫秒回归预算。并行运行其他浏览器验收时曾测得 4,010 毫秒，不能将本机结果承诺为固定四秒以内。

剩余主要等待为完整物料目录分页与保存的 BOM 工作台数据；最终并发启动时 BOM 列表约 2.0–2.3 秒。这里记录的是开发服务结果，尚未测试生产构建部署后的实际首屏。

### 可复测命令

新增可保留的开发入口计时脚本，只使用开发登录及读取，不创建业务单据；每次使用全新浏览器上下文，输出首屏、首个采购请求、重复启动次数及最慢接口。默认运行三次，可以显式设置预算用于回归：

```bash
PROCUREMENT_STARTUP_BUDGET_MS=4500 node apps/procurement-management/frontend/tests/live-startup-performance.mjs

.local/venvs/procurement-management/bin/python apps/procurement-management/backend/manage.py test \
  procurement_management_api.business_tests.test_warehouse_read_performance \
  procurement_management_api.business_tests.test_global_inventory \
  procurement_management_api.business_tests.test_warehouse_safety \
  procurement_management_api.business_tests.test_parts_planning \
  procurement_management_api.business_tests.test_bom_inventory --noinput

PROCUREMENT_TEST_PYTHON="$PWD/.local/venvs/procurement-management/bin/python" \
  node --test apps/procurement-management/frontend/tests/startup-loading.integration.test.mjs
```

后端以上 59 项测试通过；另在独立 PostgreSQL 测试库运行库存专项及跨账套并发测试，6 项通过，结束后删除测试库。新增测试覆盖查询预算、读取时间与业务版本、过期读取整体回滚、部分读取保留其他物料、全量读取使缺失物料失效。

新增 `startup-loading.integration.test.mjs` 三项浏览器专项全部通过，覆盖延迟下载、冷启动表单、需求物料真实 ID 与六位数量、合同直接链接、浏览器返回和手机布局；另外验证审批、设置、合单草稿和未保存保护。真实开发入口只读检查任务详情、进度切换及 1440×900、1024×768、390×844 刷新均通过，无根页面横向溢出或脚本错误。截图位于 `/tmp/procurement-startup-optimized-1440.png`、`/tmp/procurement-startup-optimized-1024.png`、`/tmp/procurement-startup-optimized-390.png`。

### 现有检查限制

- 全量前端单元测试 254 项，253 项通过。`disabled-feedback.test.js` 报告本轮未改动车间、既有库存弹窗和权限控件中的禁用原因提示缺项。
- 额外运行的旧合同浏览器用例停在多行合同的“同步物料信息”按钮定位；当前未改动的 `PurchaseEditor.vue` 已明确对多行合同隐藏该入口。本轮另有合同首次加载、返回和手机布局专项通过。
- 旧 `server.integration.test.mjs` 的需求创建用例仍断言数量字符串为 `10.0001`，当前接口标准为 `10.000100`，因此创建成功后该断言失败；新增专项按六位数量及真实物料 ID 验证通过。

这些旧用例及其他工作树改动未在本轮修改。Django check 和前端构建通过；本轮未修改模型、生成迁移或部署。

## 第三轮：分页与按需数据

日期：2026-11-09。本轮只改采购 App，沿用同一开发库、开发网关和启动计时脚本；没有部署，也没有新增业务表或数据库迁移。此前工作树中的车间、库存及其他 App 改动保留。

### 读取与交互

- 首页只读取权限、账套、偏好、精简业务设置和当前视图首屏。旧的完整工作台读取只在首次进入依赖它的其他模块时执行，不会在首页后台补齐。
- 新增只读 `POST /workbench/query`、`/workbench/filter-options` 和 `/workbench/export`。列表、全局统计、全局候选及完整导出复用授权后的查询层；旧工作台接口继续可用。
- 流程节点按订单分页，同一订单命中的产品同页展示；进度视图按产品分页。支持每页 20、50、100 条，默认 20 条。跨页分组重复展示标题和该组完整数量，统计与导出不会缩为当前页。
- 查询层批量准备紧凑业务事实，排除完整任务、BOM 原始快照和附件正文；流程节点只为当前页组装展示结构。进度视图保留原有 66 字段、自定义列、组合条件、空值及多级分组排序，稳定 ID 用于相同排序值的最终顺序。
- 列表页与详情缓存独立。页码、页大小、活动视图和流程条件写入 URL，支持刷新、前进后退和非当前页详情直达。文本查询防抖 300 毫秒，选择条件立即读取；过期身份、账套、视图及请求序号的回包不能覆盖新结果。
- 任务、关联采购单、生产单和 BOM 按任务或产品读取；需求和销售任务单上传使用远程物料候选，支持规格搜索、分批读取、已选 ID 回填及精确 OCR 匹配。库存办理继续实时调用仓储。
- 业务成功后只刷新相关详情、当前列表及统计；后续读取失败独立提示，不重复提交已成功的命令。模块未加载、加载中、成功及失败明确区分。手机保留原布局，通过轻量列表接口分批取齐当前视图。

回归过程中发现详情监听器对新建数组进行依赖比较，状态更新会再次触发详情读取。已改为分别监听任务 ID 和账套等标量；详情直达测试会等待网络空闲并断言完整任务仅读取一次，审批、消息和合同上下文测试同步验证该问题没有复发。

### 五次首屏测量

完成隔离测试后暂停其他验收负载；每次使用新的 Chromium 上下文。完成条件为实际流程节点表格出现、当前列表读取完成，且启动遮罩消失。改造前已使用同一条件测量五次：

| 样本 | 改造前（毫秒） | 改造后（毫秒） |
| --- | ---: | ---: |
| 1 | 3525 | 1284 |
| 2 | 3792 | 1032 |
| 3 | 3473 | 1160 |
| 4 | 3392 | 1050 |
| 5 | 3862 | 1177 |
| 中位数 | **3525** | **1160** |

首屏中位数缩短 **67.1%**，达到至少降低 30% 的目标。五次分别只发生一轮权限启动，无页面脚本错误。

| 改造后网络指标 | 结果 |
| --- | --- |
| 首屏采购 API 请求 | 每次 6 个 |
| 采购 API 解码后响应合计 | 每次 53,038 字节 |
| 当前页列表响应 | 32,164 字节 |
| 精简业务设置响应 | 9,296 字节 |
| 当前页列表接口耗时 | 419、316、456、335、450 毫秒 |
| 首个采购请求发出时间 | 488–649 毫秒 |
| 全量物料、任务、BOM、采购单、生产单、仓储汇总 | 首屏均未请求 |

脚本对所有已发出的请求断言，未完成的后台请求也计入禁止全量读取的检查。响应体积指采购 API 解码后的 body，不包括 JS/CSS/图片，也不是压缩后的线路流量。实施前未收集同口径的请求数及总响应字节，因此不计算这两项的下降百分比。这些是当前本机开发服务测量，不代表生产性能承诺。

```bash
PROCUREMENT_STARTUP_SAMPLES=5 \
  node apps/procurement-management/frontend/tests/live-startup-performance.mjs

DB_ENGINE=sqlite SQLITE_NAME=:memory: \
  .local/venvs/procurement-management/bin/python apps/procurement-management/backend/manage.py test \
  procurement_management_api.business_tests.test_workbench_pagination \
  procurement_management_api.business_tests.test_home_read_performance --noinput

PROCUREMENT_TEST_PYTHON="$PWD/.local/venvs/procurement-management/bin/python" \
  node --test apps/procurement-management/frontend/tests/workbench-pagination.integration.test.mjs \
  apps/procurement-management/frontend/tests/workbench-projection.integration.test.mjs
```

### 验证与边界

- 后端全套执行 567 项，516 项通过、51 项因数据库或外部集成条件跳过；后续收窄历史投影和当前页组装后，分页及首页性能专项 20 项再次通过。覆盖超过三页订单、多产品、部分接收、六位小数、权限和账套范围、全量统计与候选、完整 CSV、空结果、越界页及查询次数不随记录数逐条增长。
- 浏览器分页专项 4 项和投影一致性专项 2 项通过。覆盖页码与历史、列表之外的详情、完整导出、文本防抖及焦点、全局候选翻页、物料翻页和规格搜索、失败重试、旧账套延迟响应，以及 66 字段和节点事实与旧投影的一致性。
- 启动及按需表单专项 3 项、审批及合同上下文专项 7 项通过；消息、附件补传和业务成功后读取失败的 3 项操作回归通过。后两组在修复详情监听循环后重新执行。
- 额外的零部件保存、附件重试及仓库下推兼容性回归 5 项通过。其中确认弹窗需等待异步明细出现；预留请求返回不确定结果时，测试改用既有的“核对原预留请求”入口，仍验证原幂等键、附件补传和不重复发布，未改变业务保护规则。
- 1440×900、1024×768、390×844 下无根页面横向溢出；截图保存在 `/tmp/procurement-pagination-1440.png`、`/tmp/procurement-pagination-1024.png`、`/tmp/procurement-pagination-390.png`。
- 网关及命令刷新单元测试 20 项通过。全量前端单元测试执行 255 项，254 项通过；剩余 `disabled-feedback.test.js` 为既有车间、库存和权限控件禁用原因提示缺项。
- Django check、前端构建及 `appctl.py check --skip-secrets` 通过；平台检查验证 21 个清单，未验证 Secret。构建主入口 545.29 KB、gzip 约 169.95 KB，仍存在超过 500 KB 的构建提示。

更广的旧浏览器全套在本轮中途代码仍调整时运行，出现失败后已中止；不能视作完整浏览器全套通过。已确认的既有断言差异包括多行合同隐藏的旧按钮、旧单行 PDF 提示、数量字符串 `10.0001` 与标准 `10.000100`、旧成品入库入口，以及仓储专项缺少对应 Python 虚拟环境。相关消息、审批和合同上下文中的读取循环失败已修复并重新验证；未为通过旧断言改变业务规则。

另单独重跑 `product-receipts.integration.test.mjs` 仍未通过：用例期待备料表中未接收产品展示“待本人接收”，当前桌面已有物料进度时显示“物料到位 / 产品齐套”；失败前已验证未接收产品的成品采购按钮禁用。此状态列显示逻辑不在本轮修改范围，该文件后续多采购人接收步骤未完成验收，不能将本次执行视为整条用例通过。

全量统计和复杂派生筛选仍需在一次授权读取内计算全部可见的紧凑事实，CPU/内存开销仍随可见业务量增长；本轮没有引入跨请求缓存或持久化投影。浏览器测试使用临时 SQLite 和媒体目录，结束后清理；开发入口计时只读，不新增验收业务数据。
