# 二级分类采购负责人配置验收（2026-11-15）

> 代码发布状态：已于 2026-11-16 配套正式发布，见[上线核验及业务维护边界](deployment-all-pending-20261116.md)。以下保留开发/预览阶段记录；负责人设置及供应商物料生产批次导入分别按发布记录办理。

状态：已实现并进入统一前端预览，未正式部署。预览继续连接生产 API；缺少 `catalog.assignmentCategories` 时显示“后端待发布”，该区域只读。完整新链路在独立临时数据库、附件目录及 Auth 测试快照下验证，不写生产业务数据。

预览入口：<https://oa.hzmaijie.com:4433/__preview/start?app=procurement-management>，进入“设置 → 产品与采购分工 → 二级分类采购负责人”。

## 页面和数据规则

桌面使用语义表格，左列为只读二级分类及所属产品域，右列复用平台可搜索员工选择器。分类全部来自已同步、启用的来源系列；不扩展尚未同步的空分类。默认显示“未设置”，可清空，不自动填入员工，不再提供桌面新增规则或逐行移除。

分类列表是只读投影，打开页面不会填充空规则或产生未保存状态。选择人员后按系列 UUID 更新原有 `productRules.seriesPurchasers`；清空则删除该分类规则。岗位候选继续从 Auth 目录和现有采购资格读取，支持姓名、ID、全拼及首字母搜索。已失效的原负责人保留并提示重新选择。

历史手工系列及停用系列配置单独只读展示。前后端均保留历史原值；旧客户端漏传历史规则时，服务端补回原值。新增、修改历史系列规则均拒绝，不通过同名分类迁移。手机保留纵向分组、原生选择、新增和移除入口，共享来源规则及服务端校验。

字段均有独立容器，校验提示留在负责人单元格；桌面可选字段不显示必填星号。保存中禁用选择和清空，失败保留草稿，版本冲突仍按现有机制处理。公共设置对所有账套生效。

## 接口增量

`GET /api/procurement-management/settings/global` 和保存响应增加：

```json
{
  "catalog": {
    "assignmentCategories": [{
      "seriesId": "采购系列 UUID",
      "sourceCategoryId": 2,
      "name": "讲台",
      "categoryPath": [
        {"id": 1, "name": "自制设备", "level": 1},
        {"id": 2, "name": "讲台", "level": 2}
      ]
    }]
  }
}
```

`catalog.productSeries` 增加 `sourceCategoryId`，并包含仍被设置引用的停用历史系列，供只读展示。保存格式、公共设置版本、审计和权限保持原契约，不增加表或迁移。

分类路径取已应用的产品同步来源快照，并校验二级分类 ID 与系列绑定一致；失败的产品观察记录不用于推断归属。无可用来源路径时明确显示“所属产品域待同步”。分类改名、移动继续按稳定 ID 复用系列 UUID，负责人不依赖名称。

## 验证结果

| 验证 | 结果及证据 |
| --- | --- |
| 后端：设置、规则生效、产品同步、销售产品、接单审批、设置并发套件 | 63 项：57 通过，6 项 PostgreSQL 专属并发用例在 SQLite 下按原条件跳过；[日志](evidence/assignment-categories/backend.log) |
| 分类身份和保存规则 | 同名隔离、改名移动、删除缺分类资料及恢复、重复同步、重复配置、岗位资格、清空、失效负责人保留、历史配置只读与漏传保护、版本冲突均通过 |
| 设置页相关浏览器回归 | 15 项通过；[日志](evidence/assignment-categories/browser.log) |
| 最终选择器及手机收尾回归 | 5 项通过，覆盖键盘搜索、清空、冲突草稿、旧后端、手机空分类重选及正常保存、字段校验、保存中禁用；[日志](evidence/assignment-categories/assignment-browser.log) |
| 隔离真实业务 API 链路 | 1 项通过，113.703 秒（含隔离数据库初始化及浏览器操作）；[运行记录](evidence/assignment-categories/integration-result.json) |
| Django 检查 / 迁移一致性 | 无问题 / No changes detected；[检查](evidence/assignment-categories/django-check.log)、[迁移](evidence/assignment-categories/migrations.log) |
| 前端构建 | 成功，保留已有大于 500 kB 分块警告；[日志](evidence/assignment-categories/build.log) |
| 统一预览 | 用户级 frontend-preview 服务 active；预览 Vite 已提供当前组件；未登录 HTTPS 入口返回 401 和 Cache-Control: no-store |

隔离链路实际在页面保存 buyer2，选择同步产品建立销售任务，并检查接单审批自动带出 buyer2；审批通过后清空设置，新任务显示具体分类缺少负责人且后端拒绝审批。原审批任务的分工保持不变，buyer2 仍能正常接收。真实业务 API 使用隔离数据库和固定 Auth 目录快照。

整套设置浏览器测试的探测发现：历史权限测试仍假定七岗位及旧的非管理员设置入口，与当前三岗位和管理员设置边界不符。这 6 项不计入本次定向通过结果，沿用既有 PM-TEST-003 跟踪；未为通过旧夹具而恢复旧权限或放宽授权。短暂遇到另一会话正在修改工作区导入路径，路径恢复后已重新完成本次相关验证。

## 截图

- [1440×900 两列配置](evidence/settings-ui/assignment-categories-1440.png)
- [1024×768 长分类名及同名分类](evidence/settings-ui/assignment-categories-1024.png)
- [1024×768 保存冲突与历史配置](evidence/settings-ui/assignment-conflict-1024.png)
- [1024×768 字段错误留在单元格](evidence/settings-ui/assignment-field-error-1024.png)
- [390×844 手机原入口及校验](evidence/settings-ui/assignment-mobile-390.png)
- [390×844 手机正常保存](evidence/settings-ui/assignment-mobile-saved-390.png)
- [旧后端待发布提示](evidence/settings-ui/assignment-backend-pending-1440.png)
- [隔离真实设置保存](evidence/assignment-categories/saved-1440.png)
- [销售任务审批带出负责人](evidence/assignment-categories/sales-intake-buyer2-1440.png)
- [清空后新审批阻断](evidence/assignment-categories/sales-intake-missing-1440.png)

## 重跑

仓库根目录执行，Python 使用 `.local/venvs/procurement-management/bin/python`：

```bash
DB_ENGINE=sqlite SQLITE_NAME=:memory: DJANGO_DISABLE_LOCAL_APP_MIGRATIONS=1 \
.local/venvs/procurement-management/bin/python apps/procurement-management/backend/manage.py test \
procurement_management_api.business_tests.test_settings \
procurement_management_api.business_tests.test_settings_rules \
procurement_management_api.business_tests.test_product_sync \
procurement_management_api.business_tests.test_sales_products \
procurement_management_api.business_tests.test_intake_alignment \
procurement_management_api.business_tests.test_settings_concurrency --noinput

CHROMIUM_PATH=/home/h3c/.cache/ms-playwright/chromium-1228/chrome-linux64/chrome \
node --test --test-name-pattern='桌面设置恢复|移动端公共|公共设置保存|桌面跨标签|桌面离开确认|桌面全部分类|模板导入|二级分类自动|分类保存冲突|旧后端明确|手机保留新增|分类负责人保存中|跨桌面手机|账套维护和应用权限|切换账套维护' \
apps/procurement-management/frontend/tests/settings-layout.browser.test.mjs

CHROMIUM_PATH=/home/h3c/.cache/ms-playwright/chromium-1228/chrome-linux64/chrome \
PROCUREMENT_TEST_PYTHON="$PWD/.local/venvs/procurement-management/bin/python" \
node --test apps/procurement-management/frontend/tests/assignment-categories.integration.test.mjs

DB_ENGINE=sqlite SQLITE_NAME=:memory: .local/venvs/procurement-management/bin/python apps/procurement-management/backend/manage.py check
DB_ENGINE=sqlite SQLITE_NAME=:memory: .local/venvs/procurement-management/bin/python apps/procurement-management/backend/manage.py makemigrations --check --dry-run
npm --prefix apps/procurement-management/frontend run build
```

## 交付边界

本次功能和相关验证已完成，未新增技术债务，未采用名称猜测、虚构人员、权限绕过或变更历史冻结分工的临时方案。未完成工作为用户确认后的统一正式发布；本次不部署、不修改生产配置、不执行生产备份。

后续 P1：预览确认后统一发布相关未应用更改，发布前按既定要求核对新盘 XFS 并备份、完成健康检查和上线验证。正式后端上线后业务管理员需逐类设置负责人，未配置分类继续阻止新接单审批。既有 PM-TEST-003 权限测试夹具维护为 P2，不影响本次分类接口的定向验证结论。
