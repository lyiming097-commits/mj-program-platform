# 生产领料资格与委外关联详情修复验收

日期：2026-10-21。范围仅为仓储 App。保留实际 API、PostgreSQL、全部公司只读、业务权限和记账规则；没有新增端点、响应字段、模型或迁移。

## 修复结果

| 入口／条件 | 结果 | 证据 |
| --- | --- | --- |
| 未有效下达的生产任务 | 列表及来源抽屉禁用领料办理，显示原因；详情和历史记录继续可查 | 前端资格测试、浏览器未下达用例 |
| 有下达日期，或状态为已下达／已审核／已批准／下达 | 与后端既有下达规则一致；仍要求具体启用公司、同公司、来源有效且未结案 | 前端资格矩阵、PostgreSQL 资格矩阵 |
| 新建领料 | 必须选择有剩余需求的投料明细；六位小数精确比较和提交，不使用完工入库额度 | 前端 selector 与 Gateway 测试 |
| 既有草稿、待补领、待实领 | 按自身状态及服务端 `availableActions` 继续办理；不以是否还有新建额度阻断已有流程 | 前端动作测试、后端备货／实领／补领测试 |
| 来源变更或服务端不再允许推进 | 保留原记录和草稿，禁用推进，提示重新核对来源；不重新创建领料单 | 版本测试、浏览器失效动作与草稿用例 |
| 列表显示可办，表单重新读取时已未下达 | 表单显示限制原因、禁用投料勾选及生成；提交动作再次判断 | 浏览器 GET 快照变化用例 |
| 委外入库的耗用出库链接 | 只传 `{kind:'outbound', record:{id}}`；子详情通过 `ensureRecord` 读取真实记录 | 冷缓存浏览器用例，精确检查出库详情 GET 次数及 ID |
| 无效类型或空关联 ID | 打开前拒绝并显示错误，父详情保持可操作、可关闭 | 引用测试、浏览器无效 ID 用例 |
| 关联详情加载失败 | 保留错误、重试与关闭入口；Tab／Shift+Tab 留在子抽屉；重试成功后正确显示出库单 | GET 503 拦截用例 |
| 子详情返回 | Escape 或关闭只关闭当前子详情，恢复原入库详情、滚动位置及链接焦点 | 两种桌面尺寸的关联详情用例 |

### 兼容处理

当前生产任务响应没有公开数字 `revision`。前端只有在响应明确提供来源版本时才比较，不把缺失值当成版本冲突；既有领料单的来源版本校验继续由后端执行，并体现在 `availableActions`。未获准推进时显示重新核对来源的说明，未扩展响应结构。

浏览器回归还复现了从分页历史链接加载领料单时，嵌套 Vue 响应式数组无法被 `structuredClone` 克隆的问题。现在先复制 JSON API 快照，成功后再替换草稿，既保留历史查看，也避免克隆失败先清空当前表单。关联父子抽屉使用不同的标题 ID，加载／错误容器补齐可访问标题；未调整字段布局。

## 验证结果

| 检查 | 结果 |
| --- | --- |
| 失败测试先行 | 已复现未下达来源仍可办、Gateway 未拦截、后端错误公布动作，以及冷缓存关联无法打开，再实施修复 |
| 前端完整测试 | 140 项通过，含新增 12 项资格／动作／引用测试 |
| 独立 PostgreSQL 完整测试 | 240 项通过，无跳过；测试库 `test_warehouse_feeding_final` 创建后销毁，开发库不用于测试写入 |
| 前端生产构建 | 通过；既有 XLSX 独立包约 500.06 kB 的体积提示保留 |
| 浏览器整轮相关回归 | 一次执行 32 项通过：新增 14 项资格／关联详情用例，原有 18 项来源详情用例；两种桌面尺寸，无强制点击 |
| 平台检查 | 20 个 App manifests 通过，按命令跳过 Secret 文件 |
| 仓储范围差异检查 | 通过 |

浏览器通过本地 Gateway `127.0.0.1:18081`、真实 Auth 和已有验收记录运行，覆盖 1440×960、1024×768；不强制点击。新增套件拦截并拒绝所有仓储非 GET／HEAD 请求，校验请求次数为零；异常通过 GET 响应拦截构造，没有初始化、清理或推进开发业务数据。原有来源详情回归同样校验没有仓储业务写请求。

本次是两处问题及其直接关联入口的专项验收，未重跑会写入开发库的完整历史浏览器目录，不代表全部仓储流程或实体打印重新验收。

## 复现命令

平台根目录：

```bash
npm --prefix apps/warehouse-management/frontend test
npm --prefix apps/warehouse-management/frontend run build
docker exec -e RUN_MIGRATIONS=0 -e COLLECT_STATIC=0 \
  -e WAREHOUSE_TEST_DB_NAME=test_warehouse_feeding_final \
  mj_warehouse_management_backend /entrypoint.sh python manage.py test \
  warehouse_management_api.tests --settings=mj_backend.test_settings --noinput
python3 scripts/appctl.py check --skip-secrets
git diff --check -- apps/warehouse-management
```

仓储 `frontend/` 目录，运行期间不修改运行时源码：

```bash
npx playwright test tests/browser/feeding-linked-detail.spec.js \
  tests/browser/source-detail.spec.js --reporter=list
```

## 证据

截图保存于仓储 `.runtime/browser-results/` 下各用例目录，包括：

- `outsourced-linked-1440.png`、`outsourced-linked-1024.png`：冷缓存耗用出库详情。
- `outsourced-retry-1440.png`、`outsourced-retry-1024.png`：失败重试后正确单据。
- `unreleased-feeding-1440.png`、`unreleased-feeding-1024.png`：未下达任务的列表与详情限制。
- `feeding-revalidated-1440.png`、`feeding-revalidated-1024.png`：表单读取最新来源后禁用。
- `feeding-stale-source-1440.png`、`feeding-stale-source-1024.png`：原领料单保留，推进禁用。

同轮还保存六类来源详情、长文本和关联返回截图。运行时证据不纳入源码交付，重跑 Playwright 可能覆盖结果目录。
