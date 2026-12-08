> 此文记录已替换的首次设计版。当前独立数据与真实保存行为见 [独立系统发布](independent-release-20261124.md)。

# 物料管理首版设计与验证

日期：2026-11-24（北京时间）。本文记录设计与预览阶段；用户随后要求“直接部署”，已上线同一设计版本，见 [首次部署记录](deployment-20261124.md)。

## 设计范围

以产品档案 `ProductArchiveBaseBomPage_web.vue` 和 `ProductArchiveStandardBomPage_web.vue` 为业务参考，使用正式 App 脚手架新建 `material-management`。产品档案源码未改动；没有复制其业务内部模块、连接其数据库或迁移物料主数据。

使用平台白色工作台、slate 灰、蓝色主操作和系统中文字体。共享 `PlatformTopBar`、`PlatformSidebar`、`PlatformDetailDrawer`、`PlatformTableFilterMenu`、`PlatformDetailEditPicker`、`PlatformActionToast`，保留模板未保存确认与导航保护。门户 iframe 内由门户提供顶部栏；独立打开时显示共享顶部栏。桌面 216px 侧栏，详情半屏；手机仅提示使用电脑，不在本版承诺手机业务。

三个一级入口为物料档案、标准 BOM、设置。物料档案中的“生产资料”复用同一物料身份，将周期、加工、重量和工价放在专门视图，避免主表同时塞入全部扩展列。物料表固定名称列，宽表内部横向滚动，支持鼠标拖动、触控板和左右方向键。

筛选和分页写入 URL，可刷新恢复；试填内容不写入 URL、localStorage 或 sessionStorage。试填仅保存在内存，不覆盖正式行，集中列在“试填记录”。

## 当前读取合同

所有请求使用平台共享会话/API 客户端和同源 Cookie。业务 API 仍由产品档案独立校验权限。

| GET 路径 | 用途 | 消费字段/参数 |
| --- | --- | --- |
| `/api/auth/session/validate` | 校验真实登录和有效代理身份 | userId、name/nick、canUseSystemAdmin |
| `/api/product-archive/bom-permissions/` | 查看及试填入口权限 | canView、canMaintain；不修改授权 |
| `/api/product-archive/base-bom/` | 物料及回收站列表 | q、materialCategory、supplyType、workshopProcess、deleted、page、pageSize；items/total/page/totalPages |
| `/api/product-archive/base-bom/<id>/` | 读取完整物料详情 | item，基础字段、扩展字段、确认及修订信息 |
| `/api/product-archive/products/` | 选择自制设备 | productDomain=自制设备，q、page、pageSize |
| `/api/product-archive/standard-bom/?productId=<id>` | 读取产品标准 BOM | product、item.treeRows、item.explodedRows |

结构树每个节点用 `quantity` 展示单层用量，`extendedQuantity` 展示累计用量。用量汇总使用服务端 `explodedRows[].quantity`，由产品档案计算末级物料的累计数量，不在本 App 重新计算或推断。

“新增物料”“编辑试填”仅对 `canMaintain` 的当前账号可用。无查看权限时不发物料列表请求；读取失败显示错误及重试，不伪造数据或降级绕过权限。正式维护、独立物料库、独立权限分配、导入、废弃/恢复和 BOM 编辑不属于本轮实现范围。

正式保存接入前需确定物料主数据归属及与产品档案、采购、仓库的 API 合同，避免维护两个无同步规则的主档。后续任何正式发布继续遵循用户的先预览确认约定。

## 设计阶段验证结果

- 标准生成器完成全平台清单、路由、网络及新增 Secret 校验；无部署。
- `appctl.py check --skip-secrets`：24 个 App 清单与运行模型通过；该命令未校验 Secret。新增 App 的 Secret 已由生成器单独校验。
- 前端构建通过；这不是正式生产发布构建。
- 浏览器验收 7 个场景全部通过：筛选/分页/URL/导出、详情和遮罩、试填字段校验及刷新清空、浏览器返回保护、BOM 树和汇总、失败重试/空结果/字典、快速搜索防旧响应；另在权限和尺寸场景覆盖只读、无权、1024 桌面、390 手机提示。测试脚本为 `frontend/tests/materials.browser.test.mjs`（7 个子测试，含上述组合场景）。
- 完整浏览器回归针对最终 build 产物执行，避免开发服务依赖优化期间资源变动影响验收；另以隔离开发缓存完成 6 次独立浏览器源码加载，全部通过且无脚本/资源错误。开发服务测试曾出现两次空白加载，最终构建回归未复现；本 App 的临时开发依赖缓存已清理，统一预览首次打开会重新生成。
- 浏览器所有业务请求被隔离接口替换，断言没有业务写请求；截图是明确命名的验收数据，不是真实生产数据。
- 共享遮罩浏览器回归：8 个子场景通过。
- Django check 与迁移差异检查通过；脚手架后端 32 项测试，31 项通过、1 项 PostgreSQL 并发测试在 SQLite 环境跳过。未执行 PostgreSQL 生产迁移验收。
- 全仓遮罩静态检查发现费用 App 的两处既有违规：`ExpenseAttachmentField.vue:156`、`ExpenseUploadZone.vue:106`。物料管理未报违规；未更改这些无关文件。
- 统一预览服务重新读取清单后包含物料管理；预览入口真实 HTTPS 请求返回正常未登录引导（HTTP 401），保持登录保护。没有使用真实账号代操作生产资料；登录后的实际生产数据读取仍待用户预览核对。

截图及结构化结果保存在 `docs/verification/`：

- `materials-1440.png`、`materials-1024.png`：物料列表。
- `material-detail-1440.png`：半屏详情抽屉。
- `bom-1440.png`：产品 BOM 结构树。
- `materials-390.png`：手机入口提示。
- `browser-results.json`：浏览器场景结果。

设计阶段只新增 `apps/material-management/` 的业务源码，并由脚手架创建该 App 的忽略 Secret 路径；未提交 Git、未修改其他 App、根 Compose、Auth 或门户源码。此阶段的预览服务重启仅用于发现新清单；随后获得用户直接部署授权，正式上线详情单独记载于部署记录。
