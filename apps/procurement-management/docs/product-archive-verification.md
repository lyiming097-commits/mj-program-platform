# 产品档案成品接入验证记录

验证日期：2026-11-14。范围为本次接入及直接受影响的旧物料、销售、接单、BOM、工艺和仓储保护；未将全平台历史套件称为全部通过。本节记录隔离验证阶段；2026-11-15 的正式同步和部署结果另见 [正式发布记录](product-archive-release-2026-11-15.md)。

## 后端与迁移

- 新建本任务独有的 PostgreSQL 17.4 隔离容器 `procurement-product-link-check-pg`，只绑定回环随机端口，数据库用 tmpfs。完整执行到 `0072_product_catalog_identity`，迁移成功；没有连接生产数据库执行迁移。
- Django `check`：采购、产品档案均通过。两个应用 `makemigrations --check --dry-run` 均显示 `No changes detected`。产品档案使用 `PYTHONPATH=packages/platform-backend` 加载共享鉴权包。
- 最终真实外键迁移在全新 PostgreSQL 测试库重建后，`test_product_sync` 与 `test_sales_products` 共 21 项通过，`migrate --check` 通过。验证结束已删除本任务的隔离 PostgreSQL 容器及其 tmpfs 数据。
- 采购后端使用 `.local/venvs/procurement-management/bin/python`。产品档案本地旧虚拟环境缺少 Django，改用同一已安装 Django 5.2 的隔离虚拟环境并加载共享包验证，没有修改生产依赖。

| 定向验证 | 结果 | 覆盖 |
| --- | --- | --- |
| `test_product_sync`（最终版本） | 14 项通过 | 空编码的真实外键约束、两个同单位空编码身份、补码、重复同步、过旧修订、删除恢复、产品先到／物料先到、双来源并发、分类改名移动、负责人保留、身份及手工系列冲突、页事务回滚、失败续页、缺页保留、过期窗口重开 |
| `test_sales_products` + `test_settings` + `test_task_flow_alignment` | 39 项通过 | 产品来源校验、修订过期、名称／单位／数量／淘汰确认、历史有效物料兼容、产品共享物料展示与任务快照、空编码 ID 查 BOM、仓储前置保护、工程审批冻结／接收、真实目录字段适配、完整只读目录和同步异常、设置及执行回归 |
| 产品同步基础、销售建单、接单、BOM 管理／库存及仓储安全组合 | 70 项通过 | `ProductWriterTests`、`ProductRunnerTests`、当时的 `test_sales_products`、`SalesCreationTests`、`test_intake_alignment`、`test_bom_management`、`test_bom_inventory`、`test_warehouse_safety` |
| 原物料同步、PostgreSQL 销售并发、工艺路线、成品入库组合 | 38 项通过 | `test_material_sync`、`SalesCreationPostgreSQLTests`、`test_process_routes`、`test_finished_inbounds`，包括重复 UUID、重复附件和事务回滚 |
| `product_archive.test_internal_products` + `test_internal_materials` | 7 项通过 | 产品与物料签名游标、固定窗口分页、窗口后新增不混入、删除标记、淘汰状态、分类祖先改名移动修订、参数错误、只读及调用方限制 |

上表部分套件重叠，不累加为独立测试总数。一次宽范围 PostgreSQL 运行中途被终止，随后复用测试库遇到前次残留夹具；清空本任务独有的测试库后，按上述定向组合重跑通过。没有修改生产数据或放宽业务保护来处理测试夹具。

测试复现时可重新建立隔离 PostgreSQL，设置 `DB_ENGINE=postgres DB_NAME=<隔离库> DB_USER=<隔离用户> DB_HOST=127.0.0.1 DB_PORT=<隔离端口>`，再运行 `manage.py test`。不要指向生产数据库，也不要并行复用同一个 Django 测试库。

## 浏览器与真实 OCR

浏览器测试用真实采购 Django API、一次性数据库和附件目录，Auth 组织及内部产品种数来自明确测试夹具。新产品夹具只在 `tests/real-api-server.py` 且 `PROCUREMENT_TEST_PRODUCT_CATALOG=1` 时生效；生产设置、鉴权中间件、统一预览和运行时代码没有测试身份开关。产品来源接口的契约另由产品档案测试验证。

- 接单与 gateway 的 Node 定向单元回归（`intake.test.js`、`workflow-intake.test.js`、`procurement-gateway.test.js`）：18 项通过。
- `sales-task-editor.integration.test.mjs`：8 项通过。覆盖桌面空表／校验、正常建单与六位数量、OCR 回填覆盖确认、失败保留手填及原件、重试 UUID 不变、重复点击保护、草稿关闭／导航／刷新保护、390px 原上传入口、跨账套创建后打开对应任务。
- `sales-product-catalog.integration.test.mjs`：5 个场景均已通过。先完整验证前 4 项，再对样式修正后的桌面场景及新增手机场景定向复验，定向运行中未选择的 3 项明确显示 skipped。
- 1440×900、1024×768：通过键盘选择具体产品、原单／标准值对照、单位数量及淘汰确认、修改数量使确认失效、定制型号保留、无横向溢出、确认框正常尺寸及固定提交区。
- 同名无编码产品：候选包含“软件 A／软件 B”，选择 B 后提交保存具体来源 ID 53，空编码不补造；接单审批缺少办理方式时拒绝，选择委外后冻结。
- 真实 OCR 场景：上传仓库真实参考 PNG，调用实际 RapidOCR／ONNX 引擎和识别 API（未 mock 识别响应），读出原编码 `9.1.12.0202`。明确选择来源产品 51（编码 `9.1.12.0087`、台、淘汰），确认单位数量和淘汰后建单，验证原编码／最终编码同时留在来源快照且原附件保留。OCR 用实际模型运行需要约 20 秒，测试等待窗口 120 秒。
- 390×844：保留“上传销售任务单 → 选择文件 → 主动识别”的原入口与顺序；新增无编码产品选择并成功建单，无横向溢出。该手机场景 mock OCR 响应以验证交互；真实引擎验证在上一独立场景完成。
- 旧后端能力响应：明确显示“后端待发布”，错误后保留已填客户草稿；没有伪造新同步成功。

运行命令：

```bash
CHROMIUM_PATH=/home/h3c/.cache/ms-playwright/chromium-1228/chrome-linux64/chrome \
PROCUREMENT_TEST_PYTHON="$PWD/.local/venvs/procurement-management/bin/python" \
node --test apps/procurement-management/frontend/tests/sales-task-editor.integration.test.mjs

CHROMIUM_PATH=/home/h3c/.cache/ms-playwright/chromium-1228/chrome-linux64/chrome \
PROCUREMENT_TEST_PYTHON="$PWD/.local/venvs/procurement-management/bin/python" \
node --test apps/procurement-management/frontend/tests/sales-product-catalog.integration.test.mjs
```

人工查看过的最终截图：

- [1440px 差异及淘汰确认](evidence/product-catalog/confirmation-1440.png)
- [1024px 差异及淘汰确认](evidence/product-catalog/confirmation-1024.png)
- [390px 无编码产品选品](evidence/product-catalog/mobile-no-code-390.png)

## 构建、预览与发布边界

`npm --prefix apps/procurement-management/frontend run build` 通过，仍有既有的大于 500 kB 分包提示。统一预览服务为 active，未登录访问返回 401，保持原预览登录与业务权限。前端源码自动用于统一预览，未部署正式前端镜像或后端。

预览：<https://oa.hzmaijie.com:4433/__preview/start?app=procurement-management>。预览连接生产 API，生产尚无新能力，因此新产品选品显示“后端待发布”；不能用此入口声称新后端已上线。完整链路的证据来自隔离后端测试。

备份存储预检查：`findmnt -T backups -o SOURCE,FSTYPE,UUID,TARGET` 确认为 `/dev/sda[/backups/mj_program_platform]`、XFS、UUID `b6a8a116-d267-4755-b300-758729d7750b`。本次没有创建生产回滚备份；正式发布时须重新检查并完成数据库、附件、镜像及源码备份、首次同步数量核对和健康检查。

尚待用户预览确认后的正式工作：统一发布、生产首次同步，核对实际产品／系列／绑定／异常数量，配置新系列的真实负责人及上线验证。补充资料的后续项记录在 [接入矩阵](product-archive-integration.md) 和 `TECHNICAL_DEBT.md` 的 PM-INT-004；无临时权限或业务校验绕过。

## 2026-11-15 正式发布

用户确认后已完成配套发布；以上预览和未发布说明记录此前阶段。正式产品接口已可用，实际同步数量、备份、健康及权限检查见 [正式发布记录](product-archive-release-2026-11-15.md)。
