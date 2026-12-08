# 公司管理布局验收

日期：2026-11-03。范围：仓储前端的“设置 → 通用设置 → 公司管理”。

公司列表继续跟随左侧公司筛选。页面主体为公司资料，采购对接由工具栏次要入口按需打开；没有新增导航、公共 API 或数据库结构，也没有变更权限、后台同步规则或真实采购绑定。

## 实现与职责

| 模块 | 职责 |
| --- | --- |
| [WarehouseSettingsPage.vue](../frontend/src/pages/WarehouseSettingsPage.vue) | 当前公司范围、公司列表与分页、采购入口，以及向 App 传递未保存和忙碌状态 |
| [CompanySettingsPanel.vue](../frontend/src/components/settings/CompanySettingsPanel.vue) | 五列表格、名称换行、固定表头及局部操作颜色 |
| [ProcurementConnectionDrawer.vue](../frontend/src/components/settings/ProcurementConnectionDrawer.vue) | 共享抽屉、所属公司标题、关闭和重新加载的未保存保护 |
| [ProcurementConnectionPanel.vue](../frontend/src/components/settings/ProcurementConnectionPanel.vue) | 绑定配置、加载/错误展示和固定底部保存栏 |
| [useProcurementConnection.js](../frontend/src/composables/useProcurementConnection.js) | 现有读取/保存/重试、草稿快照、版本、失败恢复和过期请求保护 |
| [ProcurementWarehouseScope.vue](../frontend/src/components/settings/ProcurementWarehouseScope.vue) | 已选数量及名称摘要、按需展开的搜索多选、单页数量/多页分页 |
| [ProcurementConnectionStatus.vue](../frontend/src/components/settings/ProcurementConnectionStatus.vue) | 来源/回执数量、最近同步时间、默认折叠的异常和状态区重试入口 |

公司列表取消原有 360px 上限，由现有工作区 flex 布局分配剩余高度。公司编码、简称、状态及操作保留明确宽度，名称自适应并换行；编辑蓝色、启停次要色、删除危险色均限定在公司组件内。

抽屉沿用 `WarehouseDetailDrawer` 的宽度适配、完整遮罩点击、焦点陷阱、Escape 和入口焦点归还。打开抽屉才读取绑定；具体公司且具有管理员权限时才读取可编辑的账套及仓库候选。全部公司只提供同步状态，无保存和重试。

保存成功后保持打开并重新读取状态；保存失败或版本冲突保留草稿和原版本。写入成功但刷新失败会明确要求重新加载，保存保持禁用，恢复只重新读取，不重复发送成功命令。关闭后卸载局部草稿，旧请求通过范围、请求序号及卸载标记失效。

## 测试环境与数据边界

- Chromium 经本地 Gateway `127.0.0.1:18081`，使用真实登录及仓储只读查询。
- 布局、保存、重试、409 冲突、503 失败、延迟响应、长名称和多页数据使用浏览器隔离响应；仓库和采购配置写入不落开发库。
- 公司切换测试拦截个人公司偏好写入；普通用户用隔离会话响应验证界面限制，未改真实权限。
- 桌面尺寸为 `1440×960`、`1024×768`；所有交互使用实际点击或键盘，没有强制点击。

## 逐项验收

| 入口/场景 | 启用条件 | 实际结果与证据 |
| --- | --- | --- |
| 公司管理首屏 | 任一公司范围 | 列表首行可见，标题显示实际范围，无常驻采购区；表格填满剩余高度 |
| 长名称、多页公司列表 | 隔离 63 条公司响应 | 名称和编码换行，操作完整；表格内部滚动，表头和分页保持可见，两种尺寸均无整页横向溢出 |
| 采购对接 | 进入公司管理 | 打开前采购读取数为 0；打开后加载所属公司数据，绑定配置与同步状态分区 |
| 关闭、Escape、遮罩 | 干净草稿/未保存草稿 | 干净状态关闭并归还入口焦点；有修改先确认，继续编辑保留草稿，确认放弃关闭 |
| 设置切换及历史导航 | 抽屉存在修改 | 确认关闭后可切换设置；历史返回取消保留抽屉，历史公司切换确认放弃会关闭抽屉，再次打开无旧草稿 |
| 仓库选择 | 具体公司管理员 | 默认已选数量及两行名称摘要，展开可搜索多选；单页只显示数量，多页显示完整分页，翻页和搜索保留选择 |
| 未绑定、启用但无仓库 | 具体公司管理员 | 未绑定状态可配置；启用但无选择自动展开，校验不通过时禁用保存并说明原因 |
| 异常明细 | 存在来源或回执异常 | 默认折叠；Enter 展开后保留单号与完整异常内容 |
| 保存及冲突 | 有有效修改 | 保存成功留在抽屉并更新启停状态；409 保留输入及原 `expectedVersion` |
| 成功后刷新失败 | 隔离写成功/读失败 | 提示“操作已成功…重新加载”；恢复读取后状态更新，写入次数不增加 |
| 请求中及重试同步 | 已启用且无未保存修改 | 处理中阻止重复提交和 Escape 离开；停用绑定禁用重试；取消确认不发命令，确认使用原重试路径及公司参数 |
| 全部公司 | 公司范围为 all | 只读状态，无采购账套编辑、保存和重试入口 |
| 普通用户 | `canManageApp=false` | 显示只读原因，不加载编辑候选、不提供保存，重试禁用 |
| 延迟旧响应 | 关闭并切换公司后才返回 | 新抽屉保留新范围的状态，旧公司的响应不覆盖当前内容 |

用例位于 [company-layout.spec.js](../frontend/tests/browser/company-layout.spec.js)、[procurement-collaboration.spec.js](../frontend/tests/browser/procurement-collaboration.spec.js) 和 [settings-layout.spec.js](../frontend/tests/browser/settings-layout.spec.js)。隔离响应集中在 [company-layout-support.js](../frontend/tests/browser/company-layout-support.js)。

## 执行结果

在 `apps/warehouse-management/frontend/` 执行：

```bash
npm test
npm run build
npx playwright test tests/browser/company-layout.spec.js tests/browser/procurement-collaboration.spec.js tests/browser/settings-layout.spec.js --grep-invert '真实 Gateway|keyboard settings changes protect'
```

| 检查 | 结果 | 证据 |
| --- | --- | --- |
| 前端测试 | 347 通过，0 失败 | [frontend-tests.txt](evidence/company-management-layout/2026-11-03/frontend-tests.txt) |
| 生产构建 | 通过；既有 xlsx 分块超过 500kB 警告保留 | [build.txt](evidence/company-management-layout/2026-11-03/build.txt) |
| 浏览器专项及相关设置回归 | 同一轮 22 通过，0 失败 | [browser-tests.txt](evidence/company-management-layout/2026-11-03/browser-tests.txt) |
| 仓储范围空白检查 | `git diff --check -- apps/warehouse-management` 通过 | 本地命令退出码 0 |

浏览器日志中的 409/503 为显式注入的冲突与故障场景。本轮未运行跨 App 的真实未审批下推/代理命令，以及期初导入预览草稿用例；后者此前受本地有效仓库条件限制，本次未调整该环境。本专项不替代完整业务、真实采购写入、后台同步或后端回归，也不包含部署。

## 截图

优化前为真实只读页面；优化后公司列表为真实查询，采购抽屉使用明确标识的隔离验收响应。长名称表格使用隔离公司响应。

| 画面 | 1440×960 | 1024×768 |
| --- | --- | --- |
| 优化前 | [截图](evidence/company-management-layout/2026-11-03/before-list-1440.png) | [截图](evidence/company-management-layout/2026-11-03/before-list-1024.png) |
| 优化后公司列表 | [截图](evidence/company-management-layout/2026-11-03/list-1440.png) | [截图](evidence/company-management-layout/2026-11-03/list-1024.png) |
| 采购抽屉默认状态 | [截图](evidence/company-management-layout/2026-11-03/drawer-collapsed-1440.png) | [截图](evidence/company-management-layout/2026-11-03/drawer-collapsed-1024.png) |
| 仓库及异常展开 | [截图](evidence/company-management-layout/2026-11-03/drawer-1440.png) | [截图](evidence/company-management-layout/2026-11-03/drawer-1024.png) |
| 长名称、多页表格 | [截图](evidence/company-management-layout/2026-11-03/long-names-1440.png) | [截图](evidence/company-management-layout/2026-11-03/long-names-1024.png) |
