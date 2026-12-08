# 分类保存冲突修复（2026-11-16）

状态：分类修复已于 2026-11-16 单独正式发布，前后端均已生效；价格修改的新改动未发布。采用线上基线提取发布，详见 [分类独立发布记录](category-release-2026-11-16.md)。正式入口：<https://oa.hzmaijie.com:4433/product-archive/>。

## 问题与最终行为

1. 分类管理提交整棵分类树及 `revision`。原入口缺少保存中保护，连续操作可能共用旧版本号；失败时恢复旧快照，随后一直冲突。现在所有分类写入、整页重读及导航在保存期间受保护，失败仅撤销本次分类树变动，不把产品和权限恢复为旧快照。确认成功后，后续页面更新失败不会倒退已保存版本。
2. 旧的前端迁移逻辑会根据三级分类名称倒置合法层级，根据产品缓存补回已删除分类，并在分类为空时生成默认分类。正式 API 返回的分类现在直接按其稳定 ID、层级、顺序使用；旧迁移只用于原本的本地种子模式。
3. 分类改名原来附带按旧产品缓存生成的 `productUpdates`，可能把已被其他人移走的产品移回去。桌面分类改名现在只提交树，服务端通过分类外键同步实际仍归属该节点的产品。兼容接口仍允许显式调整产品归属，但每个 `productUpdates` 项必须带产品 `revision`；缺失、过期、无效或重复产品编号都不能静默改写。
4. “分类仍有关联产品，不能删除”同样使用 HTTP 409，曾被笼统替换成版本冲突。现在仅配置版本冲突自动同步最新分类；业务限制保留具体原因。
5. 保存结果因断网或服务异常无法确认、冲突后重读失败时，禁止继续使用旧版本提交，提供“重新加载分类”入口。不会自动重发整棵树。新增和改名输入保留；原分类被他人删除时单独展示未保存名称，可复制或明确放弃，离开仍受保护。
6. 后端读取分类与版本号时使用与分类写入一致的行锁，避免读到新分类配旧版本。等待写锁期间管理员身份被撤销，会在持锁后重新校验并拒绝写入。未变化的分类节点不再重复更新时间，避免无关分类保存使分类介绍资料版本失效。

保留原三栏布局、稳定节点 ID、业务权限与审计、有关联产品的分类删除限制。没有数据库模型或迁移变化；没有修改手机页面或生产分类数据。保留工作树中其他任务的改动。

## 验证

- 修复前浏览器用例实际复现：合法层级被倒置并补入缓存分类、改名发送过期产品归属、关联产品删除被误报版本冲突。后端用例实际复现缺少或过期产品版本仍能覆盖他人的归属修改。
- 10 项浏览器回归全部通过：保存期间重复操作/导航/整页重读保护，真实冲突与人工重试，业务删除限制，服务端空树及合法名称，产品归属保护，改名失败保留，保存响应丢失，冲突重读失败，被删除分类的输入与离开保护，三级排序/改名/删除以及 1440、1024 宽度布局。
- 浏览器使用统一预览服务已启动的产品档案 Vite、本机回环地址和隔离 mock API；未用真实业务数据做写入测试。
- 52 项后端测试在独立 PostgreSQL 17 临时数据库通过，覆盖本次新增保护、原分类/权限契约、Auth 与代理、分类介绍资料、权限继承及错误回滚。其中包含真实并发：同一版本同时保存只有一方成功，分类 GET 与 bootstrap 在写入提交后返回匹配的分类和版本号。测试数据库运行于独立容器的内存盘，不接入生产数据库；结束后删除测试容器。
- 前端 `npm run build` 成功，保留已有大包体提示；`git diff --check` 通过；统一预览健康检查正常。未登录的公网预览入口仍要求登录。

截图均为隔离测试数据：[分类管理](verification/category-management-2026-11-16.png)、[分类被删除后的输入保留](verification/category-recovery-2026-11-16.png)。

## 复验

```bash
PLAYWRIGHT_MODULE=/path/to/playwright/index.mjs CHROMIUM_PATH=/path/to/chrome \
  node --test apps/product-archive/frontend/tests/category-management.browser.mjs
npm --prefix apps/product-archive/frontend run build
```

后端使用 `.local/venvs/product-archive-versions/bin/python`，`PYTHONPATH=packages/platform-backend`。必须指向隔离测试数据库，运行：

```text
product_archive.test_category_concurrency
product_archive.test_http_contracts.ProductArchiveConcurrencyAndScopeTests
product_archive.test_auth_integration
product_archive.test_category_media
product_archive.test_regressions.ProductArchiveRegressionTests.test_category_save_synchronizes_new_domain_field_and_group_permissions
product_archive.test_regressions.ProductArchiveRegressionTests.test_category_rename_updates_managed_domain_scope_name
product_archive.test_regressions.ProductArchiveRegressionTests.test_category_save_moves_products_but_rejects_deleting_categories_in_use
product_archive.test_regressions.ProductArchiveRegressionTests.test_category_char_fields_return_400_and_roll_back
```

SQLite 可验证普通事务行为，但会跳过三个依赖 PostgreSQL 行锁的并发测试。正式发布继续遵守仓库现行要求：用户确认预览后统一发布，按新盘备份要求准备回滚材料并完成健康检查及上线验证。
