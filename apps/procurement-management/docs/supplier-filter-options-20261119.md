# 供应商往来供应商列筛选修复

2026-11-19。已更新统一前端预览，尚未正式发布。

## 原因与修改

`SupplierMaterialDirectory.vue` 的 `supplierName` 表头定义只有文本搜索配置，没有 `options` 或 `fetchOptions`。通用表格因此渲染可输入的筛选框，却没有候选可展示；修改前隔离浏览器能复现打开下拉后始终没有供应商选项。

现在在桌面筛选框打开或搜索时，复用 `supplierSupplyGateway.suppliers`，从现有 `/supplier-relations/supply-suppliers` 读取完整供应商目录，按每页 50 条加载，并展示名称及编码。候选不限于当前物料页，搜索由现有接口按名称或编码执行。

选项值继续采用现有 `material_supplier` 名称／编码搜索契约，选择后在服务端筛选，再分页显示匹配物料及供货关系；筛选变化回第一页。保留手输关键词、清除、URL 恢复及浏览器前进后退。候选缓存按会话、有效身份及桌面／手机分隔，防止旧候选跨身份或跨终端残留。手机保留既有手输筛选，不新增目录请求。

不修改后端、数据库结构、业务数据或供应商维护逻辑。保留同时进行的其他列表布局修改，包括供应商名称和维护图标布局；本次业务逻辑仅为候选读取及其桌面绑定。

## 验证

- 修改前：新增隔离浏览器场景打开供应商筛选后等待候选超时，证据为 `reproduce-before.log`。
- 修改后：完整 `material-suppliers.browser.test.mjs` 21 项通过，覆盖 1440、1024、768px 的候选显示、当前页之外供应商、编码搜索、真实筛选条件及匹配行、清除、深链刷新，以及 51 条候选分页、首次失败重试、过期搜索隔离、手机回归；原详情、页头操作、新增／删除供货关系及权限回归通过。
- 8 项定向单元通过，覆盖物料合并、参考价、筛选参数和表格过滤。
- 使用冻结源码，显式指定 `server.env.docker`，经 `scripts/frontend-release.py build` 构建成功，保留既有大分块提示。
- 统一预览健康，采购 Vite 已返回候选读取逻辑；911 个前端源码、测试及共享源码文件与冻结验证版本摘要一致。浏览器测试使用隔离模拟 API，不在生产创建测试单据。

备份、冻结源码、构建产物、日志及截图：`backups/apps/procurement-management/supplier-filter-options-20261119-020825/`。写入前确认 `/dev/sda` XFS，UUID `b6a8a116-d267-4755-b300-758729d7750b`。主要结果为 `full-material-browser.log`、`unit-tests.log`、`build.log`、`preview-verification.json` 和 `evidence/supplier-filter-options-{1440,1024,768}.png`。

## 已识别边界与后续

没有为本次修复增加临时权限、接口或数据处理妥协。验证发现共享组件 `PlatformTableFilterMenu` 的既有重试页码边界：成功翻到后续页，再重新打开且第一页请求失败时，重试可能使用上次成功页码；后续页失败时重试也可能先读取上一页，需要再加载更多。刷新页面可恢复首次读取；不影响保存的筛选条件或业务数据。

已将这一共享问题记录到 App `TECHNICAL_DEBT.md` 的 `PM-UI-001`，P2。原始失败为 `filter-browser.log`；首次加载失败重试和后续页重新加载的实际现有行为已分别验证，未将该边界宣称为修复。后续在共享控件中分别管理失败页及成功页，并补跨应用回归。

当前交付为采购前端空候选修复及统一预览；P1 后续为预览确认后按采购 App 全部待发布更改流程正式发布和核验。未正式切换服务，未操作数据库及历史清理。

预览入口：<https://oa.hzmaijie.com:4433/__preview/start?app=procurement-management>
