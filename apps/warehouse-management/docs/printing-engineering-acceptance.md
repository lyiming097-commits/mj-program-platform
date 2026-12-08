# 打印完善与工程收尾验收（2026-10-20）

本文件保留打印专项及各阶段当时的实现、原始结果；当前验收入口已转至 [业务类型与日期拆列及回归验收](table-columns-regression-acceptance.md)。当前业务原型为子模块中的 [迈杰仓库出入库管理系统(姚总)-融合版.html](../../../prototypes/迈杰仓库出入库管理系统(姚总)-融合版.html)，打印专项当时暂缓六页视觉细节调整。下文的完整回归中断及数量均为历史记录，后续结果以当前入口为准。

## 打印能力

| 对象 | 纸张及行为 | 证据 |
| --- | --- | --- |
| 入库、出库、生产领料、采购退货 | A4 纵向，四边 10mm；多页重复表头、逐行完整输出、按单位合计、签字区不拆开 | `printing.spec.js`，单页及 70 行多页 PDF |
| 调拨 | A4 横向，四边 10mm，展示调出和调入位置 | 同上 |
| 标签 | 当前公司启用规则的毫米尺寸；支持 x/×、小数及模板说明；无效模板提示并使用类型默认值，不回写配置 | `printing-layout.test.js`、`printing.spec.js` |
| 打印登记 | 业务预览不计数；显式点击先登记，失败重试复用键；标签沿用独立接口，内容就绪且尺寸校验通过后才登记并调用系统打印 | Node、后端打印及浏览器测试 |
| 失败与权限 | 窗口被阻止不登记；无法编码或标签溢出保留预览并说明原因；全部公司不允许登记 | 现有业务回归及新增打印专项 |

打印数据、渲染、纸张样式、窗口控制分别位于 `frontend/src/utils/printing/`，`warehouseDocuments.js` 保留原调用入口。全部业务字段以文本节点输出，无外部脚本、字体 CDN 或默认审批人/签字人。

标签默认尺寸：物料 50×30mm、批次 60×40mm、库位及仓库 70×35mm、单据 80×40mm、其他 60×40mm。样张直接使用所选规则；其他入口只匹配当前公司、同类型的启用规则。纸张信息不发送给打印登记接口。

## 加载测量

测量命令在本地 Gateway 真实会话中用生产构建替换前端静态资源，API 仍走 Gateway，只读取业务数据。gzip 为各实际加载文件的压缩体积之和，不代表本地开发服务器启用了 gzip。

| 指标 | 改动前 | 改动后 |
| --- | ---: | ---: |
| 入口 JS | 616,589 B | 159,749 B |
| 入口 gzip | 175,493 B | 56,593 B |
| 总览首屏实际加载 JS | 616,589 B | 451,179 B |
| 首屏 gzip 合计 | 175,493 B | 143,651 B |

入口约减少 74%，首屏实际 JS 约减少 27%，首屏 gzip 约减少 18%。数据包含并行完成的新版总览。六页与权限页按需加载，来源抽屉和退货记录不再混合静态/动态导入；页面加载失败可重新加载当前 URL，保留公司范围。原有 dirty/busy 与 beforeunload 保护继续生效。

XLSX 仍只在选择导入文件时加载，保留 CSV/XLS/XLSX；独立解析包约 500.06kB 的 Vite 提示保留，未提高警告阈值。软件解码的 `@zxing/library` 和 PNG 读取的 `pngjs` 仅为测试依赖。

```bash
node apps/warehouse-management/scripts/measure_frontend.mjs \
  --output apps/warehouse-management/.runtime/loading-after.json
```

完整数据位于 `.runtime/loading-before.json`、`.runtime/loading-after.json`；表中数据为本轮最终构建的测量结果。

## 检查与样张

环境沿用 README 的最小本地 Gateway、Auth 和仓储服务。打印专项还需要系统 `poppler-utils` 提供的 `pdfinfo`、`pdftotext`、`pdftoppm`，以及可显示中文的字体；本机使用 Droid Sans Fallback。浏览器使用 `/usr/bin/chromium`，解码测试依赖已记录在前端 lockfile。仅安装生产依赖的环境不能执行这些开发测试。

```bash
npm --prefix apps/warehouse-management/frontend ci
npm --prefix apps/warehouse-management/frontend test
npm --prefix apps/warehouse-management/frontend run build
npm --prefix apps/warehouse-management/frontend run test:e2e
docker exec -e RUN_MIGRATIONS=0 -e COLLECT_STATIC=0 \
  mj_warehouse_management_backend /entrypoint.sh python manage.py test \
  warehouse_management_api.tests --settings=mj_backend.test_settings --noinput
.local/venvs/warehouse-management/bin/python apps/warehouse-management/scripts/check_dbml.py
python3 scripts/appctl.py check --skip-secrets
git diff --check -- apps/warehouse-management
```

完整浏览器回归期间冻结 `frontend/` 文件，不安装依赖、不改源码或测试、不构建；先完成上述准备，再执行浏览器套件。测试写入仅使用明确标识的本地验收记录，不重置开发业务数据。

DBML 命令使用 README 已配置的仓储 Python 虚拟环境；系统 Python 未安装仓储完整依赖，不作为后端检查环境。

截至 2026-10-20 15:30（北京时间）的结果如下。完整浏览器回归尚未通过，不以专项测试相加替代整轮结果。

| 检查 | 结果与范围 |
| --- | --- |
| 前端 Node 测试 | 当前前端 82 项通过 |
| 生产构建 | 通过；实际加载体积见上表，保留 XLSX 独立包提示 |
| 独立 PostgreSQL | 当前 208 项通过，无跳过，66.484 秒；包含演示资料初始化与清理工具的隔离测试，不执行开发库清理 |
| 打印浏览器专项 | 8 项通过；五类单据单页／多页 PDF、四种标签纸及长码软件解码、溢出阻止、失败重试与异步页面加载 |
| 当前权限链路复验 | 1 项通过（28.9 秒）；真实管理员、续期、普通代理及服务端拒绝 |
| 其他定向浏览器证据 | 库存调整、锁定、扫码、导出及真实标签登记通过；四个此前超时的收货、盘点、库龄、销售用例定向复验通过 |
| 开发库只读核对 | `audit_warehouse_companies`：`relationshipErrors: 0`、`balanceErrors: 0` |
| 迁移与模型 | `migrate --check` 通过；`makemigrations --check --dry-run` 无变更 |
| DBML | 54 张表的字段、公司归属及公司内唯一约束检查通过 |
| 平台及差异 | 20 个 App 清单检查通过（按要求跳过 Secret）；仓储已跟踪及新增文件空白检查通过 |
| 完整浏览器回归 | 待补；新增总览测试后为 69 项，后台及前台运行仍被 SIGTERM 中断，且期间发生并行前端修改，详见下文 |

交互终端运行曾在 24 项通过后收到外部中断，退出 130、用例标记 interrupted。独立后台任务再次运行时，14:25:21 在 9 项通过后收到中断、退出 130；日志为 `.runtime/browser-full-2026-10-20T06-20-51-026Z.log`，同名 JSON 为失败状态。前端源码与测试文件在期间的 SHA-256 汇总均为 `c81727b6b926701ed72285e8b8babdf302b5782c6951dbf2905d518973670e57`，未发生变化。

随后增加进程信号跟踪：14:27:25 记录到同一用户进程 PID 1606930 主动发送 SIGTERM，任务因此退出；证据为 `.runtime/browser-signals-2026-10-20T06-27-10-015Z.log` 及 `.runtime/browser-full-2026-10-20T06-27-10-015Z.{log,json}`。这轮尚未完成任何用例。没有将这些被中断的结果记为业务断言失败或整轮通过。用户当时明确“暂时无法保证，先完成其余检查”，因此暂停重启；以下为随后恢复的实际结果。

用户恢复验收后，15:02:10 启动当前 69 项完整套件，前端汇总校验值为 `f16dc905569dad95e12f7dbc6fba805ad29fc297549a04fb70aac9c04220727f`。13 项通过后在 15:08:58 收到 SIGTERM，退出码为空、状态为 failed；日志和状态为 `.runtime/browser-full-2026-10-20T07-02-10-662Z.{log,json}`。随后前台会话再次运行，到第 20 项后退出 143；部分前段用例失败，未产生完整报告，不作整轮验收依据。

此次运行期间前端再次发生并行修改：`OverviewWorkspace.vue` 创建时间为 15:08:58，总览页面及浏览器测试修改到 15:22:30。校验值变为 `0e31cbdb3dfa3d5d8121453f6ab6d2208bcfc77ead2aac082a88e4f1125003f2`。不能将运行结果当作同一稳定版本，也不能仅凭 SIGTERM 推断存在固定运行时长限制。已保留并行实现，待稳定后重新验证。

具备连续运行条件后，用 `node apps/warehouse-management/scripts/run_browser_regression.mjs` 重跑完整套件。日志和最终退出状态保存在 `.runtime/browser-full-*.{log,json}`；只有当前全部测试通过、状态为 `passed` 且退出码为 0 才完成该项验收。这些日志不进入交付包。

15:34:10 开始的回归期间，六个总览文件在 15:36:03 再次更新，随后总览明细链接因 DOM 被替换而超时。本轮由验收任务主动 SIGINT 停止：6 项通过、1 项失败、1 项中断、61 项未运行，日志为 `.runtime/browser-full-2026-10-20T07-34-10-818Z.{log,json}`。总览指标随后独立复验通过（18.5 秒），来源办理入口复验通过；未将这次中断归因为外部停止进程。用户再次确认保持前端不变后，补跑 82 项前端测试及生产构建，15:45:08 以汇总校验值 `84c2b4086b153a76290fe42291caafa3167e35efeba6b80732e921ecb20ff156` 启动新一轮完整回归。

打印任务没有新增后端端点、模型或迁移，也未修改原型、共享组件、其他 App、Gateway 或部署配置。并行开发的演示资料与清理工具在交付清单单独标记，打印任务不调用初始化或清理写入。

整轮回归发现原盘点与调拨组合用例在约 66 秒完成，超过原有 60 秒总限时；接口日志及放长诊断限时后的整条链路均正常。现将两项独立业务拆成各自的测试，保留全部库存断言。完整套件因此由 66 项变为 67 项。

异步页面首次进入及刷新还需等待真实 API 快照；原测试将这段等待混入 10 秒控件限时，产生就绪前超时。测试支持模块现对工作区就绪单独等待 30 秒，刷新检查统一复用该等待；控件点击及业务断言仍沿用原有 10 秒限时。完整真实业务用例统一使用 120 秒预算，覆盖核验、分配、记账、调拨多阶段及刷新；数量、幂等和持久化断言保持不变。

调拨中间状态用例另复现一次就绪等待问题：审批、备货写请求分别约 101ms、127ms，但随后来源快照刷新仍持续近 10 秒，抽屉正确处于 inert、按钮禁用状态。测试现每次推进后等待下一阶段按钮可用（单独 30 秒），再进行库存断言；业务状态和控件点击限时未放宽。定向复验通过，53.7 秒；整轮通过证据仍须补齐。

各浏览器测试上下文通过已有本地开发登录入口独立建立会话，同一上下文可复用。不再向后续上下文复制整轮开始时的 Cookie，长套件的后续用例使用自己的有效会话；不创建或修改 Auth 用户，不改变代理、续期及服务端权限规则。

PDF 位于 `.runtime/printing/{inbound,outbound,transfer,requisition,purchaseReturn}-{single,multiple}.pdf`；标签 PDF 及对应 300 DPI PNG 位于同目录 `label-*.{pdf,png}`。`pdfinfo` 检查页尺寸，`pdftotext` 检查完整文字和每页表头，`pdftoppm` 栅格化后由 CODE128 解码器核对原值。长文、多单位、六位小数及长条码都在测试中覆盖。

本地样张链接（运行产物不加入源码包）：

| 单据 | 单页 | 多页 |
| --- | --- | --- |
| 入库 | [PDF](../.runtime/printing/inbound-single.pdf) | [PDF](../.runtime/printing/inbound-multiple.pdf) |
| 出库 | [PDF](../.runtime/printing/outbound-single.pdf) | [PDF](../.runtime/printing/outbound-multiple.pdf) |
| 生产领料 | [PDF](../.runtime/printing/requisition-single.pdf) | [PDF](../.runtime/printing/requisition-multiple.pdf) |
| 采购退货 | [PDF](../.runtime/printing/purchaseReturn-single.pdf) | [PDF](../.runtime/printing/purchaseReturn-multiple.pdf) |
| 调拨 | [PDF](../.runtime/printing/transfer-single.pdf) | [PDF](../.runtime/printing/transfer-multiple.pdf) |

已人工检查入库和调拨多页 PDF 的末页栅格图：重复表头、最后明细、按单位合计与四个签字位置均完整，签字姓名为空。图像为 `.runtime/printing/inbound-last-page.png`、`.runtime/printing/transfer-last-page.png`。

这些 PDF 的长明细是测试专用排版数据，不写入业务库。真实浏览器业务仍使用标识为 `warehouse-acceptance` 的本地验收记录，保持 API 与 PostgreSQL 记账验证。

## 保留的公司选择调整

按用户要求，全局公司选择移至左侧导航底部，工作区顶部不再重复显示。继续复用原有 `selectCompany`、URL 公司参数和 dirty/busy 保护；权限分配页显示当前范围但禁止切换，并明确权限为全应用范围。共享 `PlatformSidebar` 未修改。

本次调整后前端 82 项测试、生产构建、平台检查与仓储差异检查通过。独立只读浏览器检查覆盖 1440×960 和 1024×768 下六页共 12 个页面状态：选择器位于 x=0、宽 216px、底边紧贴窗口，导航不遮挡选择器，工作区没有重复入口且没有整页横向溢出；权限页禁用与范围提示通过。截图保存在 `.runtime/company-sidebar/`。

公司切换、扫码、刷新和历史导航定向用例通过；此前其余定向用例因与另一个完整套件同时运行而中止，其中一个用例在切换后的加载状态超时，不作为整轮通过证据。独立完整回归当前仍受上述外部中断阻塞。

## 实机待验收与交付边界

尚无实体设备。已验证的是浏览器/PDF 输出与软件解码；未验证打印机驱动的纸张选择、实际不可打印边距、缩放、进纸、长单分页、纸张质量和扫描枪识读。获得设备后分别检查 A4 纵/横向、四种标签尺寸、签字区及原码扫描。系统打印取消仍表示一次打印发起，不声称已经输出纸张。

| 实机待办 | 检查内容 | 当前状态 |
| --- | --- | --- |
| A4 单据 | 选择纵向或调拨横向，100% 实际尺寸，关闭浏览器页眉页脚；核对 10mm 边距、重复表头、末页合计及签字区 | 未验证 |
| 标签驱动及纸张 | 按当前规则选择 50×30、60×40、70×35、80×40mm 或用户尺寸；核对实际宽高、进纸和打印原点，不裁掉静区 | 未验证 |
| 设备分辨率及识读 | 在设备实际 DPI 下打印普通与长条码，用扫描枪核对完整原值；必要时通过现有规则调整纸张尺寸 | 未验证 |
| 实际出纸与取消 | 检查驱动取消、缺纸及重打；登记仅表示浏览器发起，不作为硬件成功回执 | 未验证 |

本轮只整理源码交付清单，不自动提交、打包或部署。正式打包必须使用平台负责人分配的真实基线；不得包含 Secret、数据库、上传、依赖、缓存、dist 和本地运行证据。

## Git 提交整理复验（2026-10-21）

按用户要求将仓储改动整理为打印与按需加载、总览工作区、演示资料管理和文档四个本地提交；未推送或部署，未在开发库执行资料初始化或清理。

- 独立 PostgreSQL 测试库 `test_warehouse_git_20261021_1258`：**208/208** 通过，无跳过，测试结束后由 Django 删除测试库。
- 前端 Node 测试 **82/82**、生产构建、Django `check`、`makemigrations --check --dry-run`、54 张表 DBML 校验及平台 20 个 App 检查通过；平台检查跳过 Secret。宿主系统 Python 缺少 `corsheaders`，DBML 校验改用已有仓储虚拟环境后通过。构建保留 XLSX 异步包约 500kB 的提示。
- 用只读的打印、总览布局和趋势定向套件验证两种桌面尺寸、五类单据 PDF、标签软件解码、失败重试和页面按需加载。首次 **13 项通过、1 项在登录阶段因 HTTP 429 失败**；限流后单独重跑该项通过。这是两次执行记录，不描述为一次 14 项全通过。
- 浏览器使用固定前端快照，前后指纹均为 `6a5a3cdc7add12b09fbac1d5232df07abed510c82bfb3e88707d74aa14fd2f00`；Gateway 与业务 API 保持真实调用。日志和退出状态位于 `.runtime/browser-full-2026-10-21T00-56-20-430Z.{log,json}` 与 `.runtime/browser-full-2026-10-21T00-58-16-975Z.{log,json}`，不纳入提交。

本次没有重新运行完整业务浏览器套件；此前完整回归的中断记录及实体打印设备待验收项继续保留。
