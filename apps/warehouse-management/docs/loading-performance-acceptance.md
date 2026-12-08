# 仓储服务端分页与首屏加载验收

日期：2026-10-21。修改仅限仓储 App；真实 Auth、PostgreSQL、全部公司只读、业务记账及交互保护保持。没有数据库结构、迁移或业务写入端点变更。

## 本次实现

| 范围 | 加载方式 |
| --- | --- |
| 总览 | 首屏只读取指标、当前待办、公司目录与看板配置；库龄及收起的辅助信息首次查看时读取 |
| 入库、出库 | `operations/movement-sources`、`operations/movement-records` 先合并业务类型、筛选、排序与去重，再取当前页；来源和实际记录独立查询，采购退货另行查询 |
| 库存与库龄 | 数据库筛选、计数、金额及按单位汇总；仅对当前页生成完整展示行，分类和仓库金额不从当前页反推 |
| 盘点与调拨 | 只读取当前作业页签；展开摘要才读取两类作业统计，不提前读取全部库存 |
| 设置 | 公司、物料、仓库、库位和条码记录分页；字段、参数等小型配置仍按完整配置组加载 |
| 详情与候选 | 按真实类型和 ID 读取详情及关联记录；物料、批次、库位按需搜索，不以列表缓存作为全部候选 |
| 导出 | 同一已应用筛选、排序，每批至多 200 条；完整读取成功才生成带 UTF-8 BOM 的 CSV，不回灌列表或实体缓存 |

默认每页 **50 张单据／50 条库存**，提供 20／50／100 切换。多物料单据完整展示，不拆页。查询、排序、页大小变化回到第一页；跨页批量选择不保留，排序保留当前页内合法选择。打开批量弹窗后冻结 ID、版本和草稿。

分页结果按页面、标签和视图区分，仅复用最近一次同查询；请求去重、深快照和请求代次避免可变筛选、身份／公司切换、过期响应互相污染。页面保留已可用内容，列表单独显示加载、错误重试、空结果；页码越界回退至最后有效页。即时文本查询防抖 300ms，输入法组合期间不发送查询。

本轮同时修复了分页后的实际业务回退：全仓盘点由服务端确定完整范围，不提交缓存中的部分库存；库存调整改为远程搜索；调拨等待有效默认接收库位；列表刷新时暂时禁用批量选择及办理；实际单据搜索继续识别来源单号和含公司编码的单据条码。退货及作业摘要使用全结果统计，导出显示进行中并阻止重复点击。

多个自定义字段映射到同一来源字段时，所有条件与内置条件同时生效，避免后者覆盖前者。导出固定开始时的资源、视图、方向和查询；导出期间切换来源／实际记录、作业或设置页签，不会改变正在生成的 CSV 类型、列或记录。

## 本次验证与测量

| 检查 | 最终结果 |
| --- | --- |
| 前端测试 | 128 项通过 |
| 前端生产构建 | 通过；入口 191.98 kB / gzip 66.02 kB |
| 独立 PostgreSQL 后端完整测试 | 237 项通过，无跳过；含并发、事务、权限、分页和查询预算 |
| 真实 Gateway 浏览器相关回归 | 一次执行 63 项通过，1440×960、1024×768，单 worker，无强制点击 |
| 模型／迁移一致性 | `makemigrations --check --dry-run` 无变更；`migrate --check` 通过 |
| DBML | 54 张业务表、全部具体字段、公司外键和唯一约束覆盖通过 |
| 平台检查 | 20 个 App manifest 及生成运行模型通过；按命令跳过 Secret 检查 |
| 仓储范围差异检查 | `git diff --check -- apps/warehouse-management` 通过 |

后端以 53 张多物料来源单验证 20／20／13 分页、跨业务全局排序、跨页查询、完整单位汇总、同 ID 不同类型及调拨去重；对比 2 条与 20 条页面的查询次数，确保完整明细只在分页后读取且无逐单据查询增长。库存与库龄验证仅构造当前页展示行、数据库汇总覆盖完整结果、候选不局限于当前页；53 条库存的全仓盘点不会被已读取的 20 条截断。

浏览器覆盖六页刷新和历史导航、分页／页大小、公司切换和过期响应、来源与实际记录切换缓存、详情返回及焦点、表头菜单与输入法、防抖、失败重试、当前页批量收货／质检、多行其他出入库、调拨选择、全仓盘点、远程库存调整、扫码、CSV、草稿保护，以及真实管理员续期和已有普通身份代理。导出竞态用例延迟真实 API 响应后切换视图，检查下载仍保留原视图的表头、记录和 BOM。

业务写入仅使用明确标识的本地验收记录。网络中断／503／日期倒置等测试中的预期错误不作为未解决故障。此前旧测试中已移除查询面板的定位改为当前表头筛选交互；新回归先复现盘点缓存截断、同字段筛选覆盖与导出切页错误，再验证修复。

证据：`.runtime/browser-report/index.html` 为最终 63 项报告；`.runtime/browser-results/` 保存分页、来源和库存详情截图，`.runtime/browser/batch-*.png` 保存批量表单截图。构建、依赖和运行时证据不纳入源码交付。本轮没有重跑整个历史浏览器目录，也未验证实体打印或生产部署。

复现命令：

```bash
npm --prefix apps/warehouse-management/frontend test
npm --prefix apps/warehouse-management/frontend run build
docker exec -e RUN_MIGRATIONS=0 -e COLLECT_STATIC=0 \
  -e WAREHOUSE_TEST_DB_NAME=test_warehouse_pagination_final \
  mj_warehouse_management_backend /entrypoint.sh python manage.py test \
  warehouse_management_api.tests --settings=mj_backend.test_settings --noinput
docker exec -e RUN_MIGRATIONS=0 -e COLLECT_STATIC=0 \
  mj_warehouse_management_backend /entrypoint.sh python manage.py makemigrations --check --dry-run
docker exec -e RUN_MIGRATIONS=0 -e COLLECT_STATIC=0 \
  mj_warehouse_management_backend /entrypoint.sh python manage.py migrate --check
.local/venvs/warehouse-management/bin/python apps/warehouse-management/scripts/check_dbml.py
python3 scripts/appctl.py check --skip-secrets
git diff --check -- apps/warehouse-management
```

在仓储 `frontend/` 目录串行运行浏览器回归，运行期间冻结运行时源码：

```bash
npm run test:e2e -- --workers=1 \
  tests/browser/server-pagination.spec.js \
  tests/browser/batch-operations.spec.js \
  tests/browser/loading-strategy.spec.js \
  tests/browser/table-header-filters.spec.js \
  tests/browser/pagination-actions.spec.js \
  tests/browser/pages.spec.js \
  tests/browser/source-detail.spec.js \
  tests/browser/inventory-trace.spec.js \
  tests/browser/auth.spec.js
```

### 五轮首次加载测量方法

同机、本地真实 Gateway、同一开发库、全部公司；改造前后各五轮，六页及两个桌面尺寸串行执行。每页使用新的 Chromium 上下文，不复用页面或业务查询缓存；不通过固定等待计算可见时间。数据库缓冲和 Vite 服务端转换缓存不主动清除。回归按约定追加了验收记录，后测库中的记录更多，未为性能对比清库或删除业务数据。

`visibleMs` 为导航开始到当前工作区及主列表完成加载；总览为指标与当前待办可用。随后等待网络空闲统计仓储 API 的请求数与响应体积；不把这段等待计入可见时间。体积为浏览器 Resource Timing 的 `encodedBodySize`；下表使用五次中位数、十进制 kB。设置基线只等工作区挂载，后测还等待列表，因此设置耗时仅列实测值，不计算改善百分比。

原始证据为 `.runtime/pagination-before-1.json` 至 `-5.json`、`.runtime/pagination-after-1.json` 至 `-5.json`。测量期间不并行运行测试或其他测量。每次检查无仓储业务写请求、页面脚本错误或整页横向溢出。

### 五轮测量结果

| 页面 | 首屏 API 请求数：前 → 后 | 响应体积 kB：前 → 后 | 体积减少 |
| --- | ---: | ---: | ---: |
| 总览 | 10 → 4 | 831.6 → 63.4 | 92.4% |
| 入库 | 9 → 6 | 1196.2 → 246.7 | 79.4% |
| 出库 | 10 → 6 | 1432.0 → 264.4 | 81.5% |
| 库存 | 11 → 6 | 868.9 → 195.4 | 77.5% |
| 盘点与调拨 | 8 → 5 | 1014.7 → 273.1 | 73.1% |
| 设置 | 3 → 5 | 87.0 → 148.5 | 增加 70.7% |

| 页面 | 1440×960 可见时间 ms：前 → 后 | 时间减少 | 1024×768 可见时间 ms：前 → 后 | 时间减少 |
| --- | ---: | ---: | ---: | ---: |
| 总览 | 1297 → 789 | 39.2% | 1221 → 758 | 37.9% |
| 入库 | 2288 → 1192 | 47.9% | 2108 → 1333 | 36.8% |
| 出库 | 2025 → 1019 | 49.7% | 1930 → 1031 | 46.6% |
| 库存 | 1393 → 958 | 31.2% | 1373 → 929 | 32.3% |
| 盘点与调拨 | 1296 → 817 | 37.0% | 1232 → 831 | 32.5% |
| 设置 | 808 → 901 | 等待条件不同 | 791 → 877 | 等待条件不同 |

本轮规定的五个业务首屏 API 体积至少下降 60%、入出库两个尺寸可见时间中位数至少下降 30%，均达到。前后各 60 次测量全部完成，没有通过复用查询缓存或固定等待制造首次加载收益。

### 实际剩余开销与边界

- 设置页仍需读取用于物料仓库名称映射的公共仓库目录；本地验收库已超过 200 个仓库，该目录两次请求约 106.5 kB，加公司目录 15.6 kB 与当前页物料 26.1 kB，共约 148.5 kB。本页没有体积改善，单独保留此结果；没有将其计算为业务首屏收益。列表本身仍为服务端 50 条分页。
- 入出库聚合需要读取匹配单据的轻量标识与真实进度来执行跨类型自然排序，只为当前页载入完整模型及明细；全结果统计仍有实时数据库查询成本，未缓存库存或进度事实来替代实时校验。
- 测量使用 Vite 开发服务。分页和候选控件使首屏源码模块增加约 7–12 个、脚本响应增加约 166–275 kB；本轮减少的是业务 API 数据，未声称首屏 JavaScript 总量下降。生产构建入口 191.98 kB / gzip 66.02 kB；既有 XLSX 独立包 500.06 kB 仅导入文件时加载，保留体积提示，未提高阈值。
- 本机入库中位数仍约 1.2–1.3 秒、出库约 1.0 秒，包含真实会话、代码加载、实时查询和表格渲染，不承诺瞬时显示或生产网络下的相同耗时。未清理开发库、提交或部署。

```bash
for measurement_round in 1 2 3 4 5; do
  node apps/warehouse-management/scripts/measure_page_loading.mjs \
    --output "apps/warehouse-management/.runtime/pagination-after-${measurement_round}.json" || exit 1
done
```

## 历史阶段：分页前的加载排查

以下保留此前阶段的原始数据与结论。此阶段尚未新增聚合分页端点，仍读取完整集合；不代表本次分页后的加载策略。

日期：2026-10-21。范围限仓储 App；沿用真实 Auth、PostgreSQL、公司范围、权限、完整列表和全量导出，不增加端点或数据库迁移。

### 原因与修复

此前按页面加载集合已经减少了请求范围，但没有解决以下耗时：

1. 库存余额和库龄序列化逐行读取物料所属公司；库位序列化逐行读取仓库及公司，查询次数随记录数增长。余额查询预取 `material__company`，主数据视图按资源预取用于响应的归属关联。
2. 总览趋势为七天分别查询入库、出库次数。改为两个按日期分组的查询，保留原统计口径和无记录日期的零值。
3. 当前页面组件此前在数据加载完毕后才开始下载。`lazyView` 提供缓存且可失败重试的预加载；通过会话验证后，App 并行下载当前路由组件和读取其数据，挂载继续受原有加载及导航保护控制。
4. 业务办理容器静态导入了尚未打开的表单和抽屉。改为打开时加载，包括采购/生产/销售表单、质检与退货、明细抽屉和批量采购弹窗。其他路由与未打开的业务表单不随总览首屏提前下载。

同时修复当前工作树 `InventoryTrace.vue` 的未闭合 `span`，该错误会导致引用它的页面编译失败。将通用动作弹窗的扫码函数改为直接从扫码模块导入，消除拆包后的跨 chunk 循环警告。

既有按页面集合缓存、公司切换失效、过期请求保护和业务写入后定向刷新保留；未改变客户端筛选或导出范围。

### 后端查询实测

对当前本地开发库、具体公司 `mj`，使用 URL 级 DRF 请求读取接口，捕获 SQL 次数；仅替换经过独立测试的身份入口，不经过浏览器和网络。修复后连续三轮查询次数一致，响应均为 200。库存余额、库龄使用 `pageSize=200`，库位响应为 166 条。

| 接口 | 修复前 SQL 次数 | 修复后 SQL 次数 | 修复后三轮耗时（ms） |
| --- | ---: | ---: | --- |
| 总览 | 325 | 29 | 262 / 116 / 122 |
| 库存余额 | 205 | 5 | 63 / 67 / 64 |
| 库龄 | 287 | 3 | 51 / 57 / 51 |
| 库位 | 335 | 3 | 65 / 18 / 15 |

这些是进程内接口耗时，不等同于页面可见时间。查询预算回归覆盖多行余额、库龄、库位及七天趋势；修复前能够复现预算失败，修复后通过。

### 真实 Gateway 页面实测

命令：

```bash
node apps/warehouse-management/scripts/measure_page_loading.mjs \
  --output apps/warehouse-management/.runtime/loading-pages-20261021-after.json
```

使用本地 Chromium、真实 Gateway 和开发登录、全部公司范围；每页新建无缓存浏览器上下文，六页和两个尺寸串行测量。`visibleMs` 为导航开始到业务工作区可见，不包含随后等待网络空闲的时间。API 请求数和响应体积包含首屏各集合的全部分页读取。

| 页面 | 1440×960 可见时间（ms） | 1024×768 可见时间（ms） | API 请求数 | API 响应体积（约 kB） |
| --- | ---: | ---: | ---: | ---: |
| 总览 | 1359 | 1208 | 10 | 832 |
| 入库 | 2108 | 2062 | 9 | 1196 |
| 出库 | 1975 | 1986 | 10 | 1432 |
| 库存 | 1220 | 1222 | 11 | 869 |
| 盘点与调拨 | 1188 | 1246 | 8 | 1015 |
| 设置 | 760 | 743 | 3 | 87 |

十二次测量均无页面脚本错误、仓储业务写请求或整页横向溢出。登录会话只留内存；测量脚本禁止非本机 Gateway。

这是服务已启动情况下的单次本机开发环境采样，前端由 Vite 提供源码模块，不作为部署性能保证。历史脚本包含不同等待条件的计时，不与本表计算提升百分比。

生产构建入口约 **168.90 kB / gzip 58.91 kB**。仅保留既有 XLSX 独立包约 500.06 kB 的体积提示；仍在文件导入时加载，没有提高警告阈值。

### 验证结果与复现命令

| 检查 | 结果 |
| --- | --- |
| 前端测试 | 106 项通过 |
| 前端生产构建 | 通过 |
| 独立 PostgreSQL 定向测试 | 28 项通过；含查询预算、总览、库存、主数据、公司及来源查询 |
| Gateway 浏览器定向回归 | 一次执行 10 项通过，两个桌面尺寸，单 worker |
| 平台检查 | 通过；按命令跳过 Secret 检查 |
| 仓储范围 `git diff --check` | 通过 |

```bash
npm --prefix apps/warehouse-management/frontend test
npm --prefix apps/warehouse-management/frontend run build

docker exec -e RUN_MIGRATIONS=0 -e COLLECT_STATIC=0 \
  -e WAREHOUSE_TEST_DB_NAME=test_warehouse_loading_20261021 \
  mj_warehouse_management_backend /entrypoint.sh python manage.py test \
  warehouse_management_api.tests.test_query_performance \
  warehouse_management_api.tests.test_overview_aging \
  warehouse_management_api.tests.test_inventory_api \
  warehouse_management_api.tests.test_master_api \
  warehouse_management_api.tests.test_companies \
  warehouse_management_api.tests.test_source_list_queries \
  --settings=mj_backend.test_settings --noinput

python3 scripts/appctl.py check --skip-secrets
git diff --check -- apps/warehouse-management
```

在仓储 `frontend/` 目录运行本次浏览器定向回归；运行期间冻结前端文件：

```bash
npx playwright test \
  tests/browser/loading-strategy.spec.js \
  tests/browser/pages.spec.js \
  tests/browser/printing.spec.js \
  tests/browser/overview-layout.spec.js \
  --grep 'current route code|unopened business dialogs|six business pages|business dialog protects|route chunks load|overview uses one primary' \
  --reporter=list
```

新增浏览器测试暂缓当前页依赖 API，确认页面模块已同时开始下载；检查总览没有请求未打开的表单模块，并确认第一次打开其他入库可用、Escape 后焦点归还。配合既有用例覆盖六页刷新及历史导航、加载失败重试和弹窗未保存保护。本轮只读浏览器回归未新增或清理业务记录，不将定向结果描述为完整业务套件通过。

### 当时仍保留的开销

- 入出库保留完整来源和单据，以支持现有客户端筛选及全量导出。当前开发库一页生产任务约 475 kB、采购约 355 kB、调拨约 436 kB，仍占加载时间；未擅自删减响应或改成首屏限量。
- 开发模式存在较多源码模块请求；上表与生产构建体积属于不同测量口径。
- 本轮没有重跑全部写入型业务浏览器套件，也没有执行生产部署。既有业务阶段与打印验收记录继续保留，实体打印待验证项不变。
