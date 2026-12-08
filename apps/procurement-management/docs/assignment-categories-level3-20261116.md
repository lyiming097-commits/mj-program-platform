# 三级分类采购负责人（2026-11-16）

> 发布状态更新：2026-11-16 已配套正式发布，统一预览已连接更新后的正式 API。下文保留实施及候选验收过程，当前状态以[正式发布记录](deployment-workshop-aps-20261116.md)为准。

状态：已实现，前端进入统一预览；本次没有正式部署、执行生产迁移、导入 Excel 分工或修改人员授权。统一预览继续连接生产 API，当前后端尚不支持三级分工，负责人区域明确显示“后端待发布”并禁用编辑。完整功能在隔离后端验证。

预览入口：<https://oa.hzmaijie.com:4433/__preview/start?app=procurement-management>，进入“设置 → 产品与采购分工 → 三级分类采购负责人”。

## 最终行为

- 桌面左列显示三级分类，下方显示“产品域 / 二级分类”，右列选择一名采购负责人。同名分类按稳定来源 ID 分开配置，分类改名、移动继续沿用原身份。
- 保留搜索、清空、未设置、保存中禁用、失败草稿、版本冲突和统一保存。手机保留原布局、新增规则、原生选择和移除入口，共享三级分类来源和服务端校验。
- 产品同步改为以三级分类建立采购系列。原产品、物料 UUID 及 BOM 绑定保留；原来源修订未变化时也会对账并修正原二级关联，不要求产品档案先改一次资料。
- 原二级分类与手工系列分工继续只读保存在历史配置中，服务端保留漏传的历史规则，不按名称或父类负责人复制到三级分类。
- 待审批任务按来源产品 ID 读取当前已应用的三级分类；旧编码物料任务兼容按已经建立的产品绑定读取。审批时冻结三级分类和办理方式；分类变化使未完成的旧校对签名失效，要求刷新。已审批任务继续使用原分类、分工和签名，后续产品同步不会改派。
- 有二级、尚无三级分类的产品继续同步为可选产品，允许形成待校对任务；审批明确提示补齐三级分类。没有虚构分类或自动套用父类分工。

## 接口与迁移

设置的保存格式继续为 `productRules.seriesPurchasers[{seriesId,userId}]`。完整设置响应增加 `catalog.assignmentCategoryLevel: 3`；`assignmentCategories` 的 `sourceCategoryId` 指向第三级稳定 ID，`categoryPath` 包含完整三级路径。采购系列资料增加 `sourceCategoryLevel`。

前端必须同时收到三级能力标记及分类列表才允许编辑；只提供原二级列表的后端也会明确提示待发布，避免把二级分工误当三级写入。

新增迁移 `0078_assignment_category_level` 为采购系列增加来源层级，原已有来源系列标记为 2，不修改既有配置、产品关联或历史任务。后续原产品同步 worker 在正常全量轻量对账中建立三级关联，无需增加服务。正式发布须配套迁移、后端、前端及 worker；不能只发布前端后宣称完整功能可用。回退按正式发布时的数据库及镜像备份整体办理。

## 正式资料只读核对

本次核对的 741 个 ready 产品中，736 个具备三级分类，涉及 77 个三级分类；另 1 个既有身份冲突产品不在上述 ready 数量中。以下 5 个 ready 产品只有二级分类，应由产品档案维护人员补齐：

| 产品档案 ID | 产品 | 型号 | 当前上级分类 |
| --- | --- | --- | --- |
| 142 | 玻璃隔断 | CP-012 | 配套工程 / 成品安装工程 |
| 143 | 金属踢脚线 | CP-013 | 配套工程 / 成品安装工程 |
| 1178 | 高效管理软件 | 无（档案原值） | 自有软件 / 高校管理软件（部门层面） |
| 1179 | 家庭作业智能体平台 | 无（档案原值） | 自有软件 / K12管理软件（全校层面） |
| 1176 | K12智慧教育平台 | 无（档案原值） | 自有软件 / K12管理软件（全校层面） |

三级分类仍不能完全表达 `产品采购分工-2026.3.25.xlsx` 的拟分工：“信息发布产品”内，智能班牌拟归谢凯波，数字时钟及媒资传输终端拟归龙茹茹；“幼教产品”内，壁挂机拟归谢凯波，自助机拟归郑海燕。本次遵照一类一人的规则实现三级分工，没有自动添加产品例外，也没有导入存在冲突的负责人。

正式系统已有的“智能讲台系列产品 → 朱旺”应保留为二级历史配置。谢凯波、郑海燕、龙茹茹的采购岗位授权仍须由有权管理员维护，本次不变更授权。

## 验证

| 项目 | 结果 |
| --- | --- |
| PostgreSQL 业务与并发回归 | 69 项全部通过，无跳过；[日志](evidence/assignment-categories-level3/backend-postgres.log) |
| PostgreSQL 迁移升级验证 | 1 项通过；实际从 0077 升级至 0078，验证二级来源、手工系列、产品关联、分工数据及设置版本保留；[日志](evidence/assignment-categories-level3/migration-postgres.log) |
| 分类及审批关键行为 | 同名分类隔离、同父级三级分类分给不同负责人、改名移动、无修订变化对账、无三级仍可建单但不能审批、二级历史只读及漏传保留、旧待审批读取三级、旧签名拒绝、两种历史审批冻结及接收均通过 |
| 最终锁序复核后的 PostgreSQL 回归 | 设置与并发 21 项再次通过；[日志](evidence/assignment-categories-level3/backend-final.log) |
| 设置页浏览器定向回归 | 7 项通过；覆盖键盘搜索、两列对齐、长名称与上级路径、清空、冲突草稿、旧二级后端禁用、保存中禁用、手机选择与断点切换 |
| 隔离真实业务 API 浏览器链路 | 1 项通过，约 113 秒；实际页面保存负责人 → 选品销售建单 → 审批带出负责人 → 清空后阻止新审批 → 原审批接收。使用独立 SQLite 数据库和 Auth 测试目录，无生产写入 |
| Django 检查 / 迁移一致性 | 无问题 / No changes detected；[检查](evidence/assignment-categories-level3/django-check.log)、[一致性](evidence/assignment-categories-level3/migrations.log) |
| 前端构建 | 成功；保留既有大于 500 kB 的分块警告 |
| 统一预览 | 服务 active；未登录入口返回 401；生产后端确认尚无三级能力标记，未绕过登录或业务权限 |

验证摘要和资料缺项见 [validation-summary.json](evidence/assignment-categories-level3/validation-summary.json)。浏览器截图使用隔离测试数据：

- [1440×900 三级分类](evidence/settings-ui-level3/assignment-categories-1440.png)
- [1024×768 上级路径与长分类名](evidence/settings-ui-level3/assignment-categories-1024.png)
- [1024×768 冲突草稿与历史配置](evidence/settings-ui-level3/assignment-conflict-1024.png)
- [390×844 手机正常保存](evidence/settings-ui-level3/assignment-mobile-saved-390.png)
- [旧后端明确待发布](evidence/settings-ui-level3/assignment-backend-pending-1440.png)
- [实际销售任务审批带出负责人](evidence/assignment-categories-level3/sales-intake-buyer2-1440.png)

## 重跑

使用隔离 PostgreSQL 数据库执行以下 Django 测试，不连接生产数据库：

```bash
.local/venvs/procurement-management/bin/python apps/procurement-management/backend/manage.py test \
  procurement_management_api.business_tests.test_settings \
  procurement_management_api.business_tests.test_settings_rules \
  procurement_management_api.business_tests.test_product_sync \
  procurement_management_api.business_tests.test_sales_products \
  procurement_management_api.business_tests.test_intake_alignment \
  procurement_management_api.business_tests.test_settings_concurrency \
  procurement_management_api.business_tests.test_assignment_migration --noinput

CHROMIUM_PATH=/home/h3c/.cache/ms-playwright/chromium-1228/chrome-linux64/chrome \
node --test --test-name-pattern='三级分类自动|分类保存冲突|旧后端明确|手机保留新增|分类负责人保存中|跨桌面手机|公共设置保存冲突' \
  apps/procurement-management/frontend/tests/settings-layout.browser.test.mjs

CHROMIUM_PATH=/home/h3c/.cache/ms-playwright/chromium-1228/chrome-linux64/chrome \
PROCUREMENT_TEST_PYTHON="$PWD/.local/venvs/procurement-management/bin/python" \
node --test apps/procurement-management/frontend/tests/assignment-categories.integration.test.mjs
```

未新增技术债务，未采用临时匹配或权限降级。未完成事项为正式统一发布及业务配置；P1 为补齐 5 个产品的三级分类、明确表格同类多人冲突和采购岗位授权，再维护三级负责人。正式发布前仍须确认新盘备份、保留全部既有配置与无关工作树修改，完成配套迁移、同步数量核对及上线验证。
