# 资料管理自定义产品树右键维护（2026-11-25）

正式发布状态：已于北京时间 2026-11-25 17:21:56 与资料管理前后端一并上线，含移除三点按钮和共用右键菜单样式。下文保留实施及预览验证过程，最新上线结果见 [全部待发布更改发布记录](2026-11-25-all-unpublished.md)。

## 实现

- 保留原列表、展开折叠与产品选择，桌面增加右键菜单、Shift+F10／菜单键入口和空白区域新建树。按最新要求移除各行三点按钮及其占位，节点维护通过右键菜单进入。方向键、Home／End、Enter、Esc、焦点归还、视口边缘定位及滚动关闭均支持。
- 共享维护适配器调用硬件／软件需求工作区已有表单与写入方法，首次操作读取最新树详情。产品的标识、封面、软件产品档案关联等沿用原校验与保存流程。
- 分层支持树、产品域、目录、产品编辑、同级／下级创建、移动、排序、启停与删除。产品域保持根层，产品保持叶子，移动限制同树；排序包含全部同级和停用节点，边界禁用，冲突刷新后须重新操作。
- 维护权限继续使用 `requirement.edit`，服务端独立校验。`version.manage` 不授予产品树维护权限；真实停用节点可维护，历史快照保持只读。
- 保存更新数量、名称、封面和路径并通知已加载的需求页；保留当前产品、资料页签和展开状态，删除当前对象时清理失效选择。失败保留输入，身份变化拒绝过期读取和后续封面提交。
- 接入原草稿、上传、提交及浏览器历史离开保护。移动写入成功但刷新失败时明确提示，允许重新维护读取或离开。未新增手机入口；桌面打开的编辑草稿在跨断点时保留。
- 沿用现有 API 和数据库结构。本次后端仅补齐树／节点删除提示中的“开发资料”；开发资料引用计数属于前一资料管理功能的工作树改动，未重复实现或新增迁移。

## 验证

| 检查 | 结果 |
| --- | --- |
| 新增资料列表维护浏览器测试 | 9 个子场景通过，含父测试输出 10 项 |
| 原硬件／软件树维护回归 | 30 个排序、移动、冲突、失败、焦点、跨断点草稿场景，加右键删除回归，输出共 32 项通过 |
| 原资料管理浏览器回归 | 6 个子场景通过，含父测试输出 7 项 |
| 维护菜单／版本目录／完整同级排序单测 | 29 项通过 |
| 后端树与开发资料专项 | 隔离内存 SQLite：40 项，39 通过；1 项 PostgreSQL 并发行锁测试按设计跳过 |
| 验证构建 | 通过；输出 `/tmp/dev-management-catalog-maintenance-final-build`，未替换生产产物 |
| 差异检查 | `git diff --check -- apps/dev-management` 通过 |

浏览器检查覆盖 1440×960、1024×768 的各层级与空树操作、产品完整编辑及封面、移动路径、重名、排序启停、引用阻止删除、409、503、草稿离开保护、旧身份延迟响应和 390 像素手机无新增入口。原资料回归覆盖页签 URL／历史、产品隔离、上传预览下载、只读和上传中保护。浏览器使用真实组件和 HTTP API 客户端，隔离上下文 mock 服务端，未知接口返回错误；没有写生产业务或权限数据。

复现入口：

```bash
node --test apps/dev-management/frontend/tests/version-catalog-maintenance.browser.test.mjs
node --test apps/dev-management/frontend/tests/custom-product-context-delete.browser.test.mjs apps/dev-management/frontend/tests/custom-product-workspace-order.browser.test.mjs
node --test apps/dev-management/frontend/tests/development-materials.browser.test.mjs
node --test apps/dev-management/frontend/src/components/product-development/custom-catalog-maintenance.test.js apps/dev-management/frontend/src/components/product-development/version-product-catalog.test.js apps/dev-management/frontend/src/components/product-development/custom-product-node-order.test.js
DB_ENGINE=sqlite SQLITE_NAME=:memory: .local/venvs/dev-management-materials/bin/python apps/dev-management/backend/manage.py test dev_management_api.tests.test_custom_product_trees dev_management_api.tests.test_development_materials --noinput
```

证据在 `.codex-artifacts/development-materials/`：`catalog-maintenance-browser.log`、`catalog-materials-regression.log`、`catalog-maintenance-unit.log`、`catalog-maintenance-build.log`；界面截图为 `catalog-context-1440.png`、`catalog-context-1024.png`，已人工核对菜单及无横向溢出。

最新交互调整：移除所有节点右侧三点按钮、图标引用及按钮占位样式，维护使用节点右键菜单；键盘菜单入口、原选择／展开操作与底部新建树按钮保留。浏览器用例已改为直接右键节点操作，9 个子场景（含父测试共 10 项）全部通过，截图已更新；验证构建输出 `/tmp/dev-management-catalog-maintenance-no-dots-build`，日志为 `catalog-maintenance-no-dots-build.log`，差异检查通过。统一预览的当前模块返回 HTTP 200，确认不再含三点按钮且保留右键菜单。未修改后端或新增技术债务。

菜单样式复用：将需求思维导图的菜单外观提取为 `product-catalog-context-menu.css`，由思维导图和资料管理目录菜单共同使用。保留原白底圆角、阴影、行高、图标间距、蓝色悬停和红色删除分隔区；目录菜单补齐编辑、新建、移动、排序、停用／恢复及删除图标，在移动排序前增加分组线，截图标注的红框不属于界面。各菜单继续保留原焦点、权限、禁用、视口定位及关闭行为。

本轮验证：资料目录维护与原思维导图删除回归合计 11 项通过，日志 `catalog-menu-style-browser.log`；验证构建通过（21.59 秒），输出 `/tmp/dev-management-catalog-menu-style-build`，日志 `catalog-menu-style-build.log`。人工核对重新生成的 `catalog-context-1440.png`、`catalog-context-1024.png`，菜单包含图标和分组，页面无横向溢出；手机原布局用例通过。统一预览使用当前工作区源码，已验证共用样式模块可读取；最终复核服务健康，未登录入口按预期返回 401，Vite 随已授权访问按需启动。未修改后端、权限或生产环境，无新增技术债务或临时方案。待预览确认后按原流程发布。

## 交付与边界

统一预览：<https://oa.hzmaijie.com:4433/__preview/start?app=dev-management>。当前预览 Vite 已返回新增目录菜单模块（HTTP 200），外部未登录入口返回 401，保留登录及权限校验。未使用真实账号修改生产数据，因此服务端交互验收依据隔离测试，登录后的生产 API 联调需用户在预览中确认。

本次没有生产部署、数据库迁移或生产附件操作。前一开发资料功能的迁移 `0082_development_materials` 与后端仍须按发布流程一并处理；预览不会发布后端。

功能已完成，无新增技术债务或临时业务妥协。待办为预览确认后的正式发布；优先完成预览确认，发布时执行既定备份、配置预检与上线验证。SQLite 跳过的并发行锁边界沿用前一资料功能已完成的 PostgreSQL 验证，本次未改变锁实现。
