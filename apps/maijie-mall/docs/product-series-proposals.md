# 商城分类提议

桌面商城在当前选中的一级、二级、三级或四级产品分类标题旁显示“我要提议”，位置为右侧商品列表最上方。弹窗固定当前分类与上级路径，不要求选择具体产品；三级仍使用“对应产品系列”，其他层级使用“对应分类”。商品卡片原入口继续针对具体产品。手机及方案选品入口保持原有行为。

各层级分别统计直接向该分类提交的未完结提议，不汇总父分类、子分类或具体商品的提议，同名分类按完整路径隔离。四级分类直接对应自身，不回退到上级系列。一级至四级快捷入口扩展已于 2026-11-20 正式发布，候选与正式三尺寸浏览器验收通过，见 [MJ-20261120-008](operation-log/records/MJ-20261120-008.md)。

## 数据与接口

- 不新增数据库字段或迁移。复用开发管理现有 `productScopeLevel: productDomain | categoryA | categoryB | levelFour` 及对应层级完整路径，创建时不传 `productArchiveId`，来源固定为 `product-category-proposals`。
- 创建、名称序号、附件、审核、删除及驳回重提继续使用现有商城代理和开发管理内部 API；不为系列创建虚拟商品，也不按系列中的商品逐条生成提议。
- `GET /api/maijie-mall/product-requirements` 新增可选分类筛选参数：`productScopeLevel` 和该层级完整路径。只能搭配分类来源，不能混用 `productArchiveIds`；缺少上级、未知层级或多余下级路径返回 422。
- 商城代理只读取原分类来源的提议，再按层级和完整路径精确过滤。返回 `items`、`total`，设置 `Cache-Control: private, no-store`。已有不带分类筛选的请求保持兼容。
- 前端同时精确过滤，兼容统一预览仍连接旧版商城 API。生产开发管理已具有分类提议契约，预览不需要先发布后端。
- 计数仅含本分类的待审核、未排期、排期中、待讨论、开发中和暂停提议，不累计商品、父分类、子分类、兄弟分类或其他路径下的同名分类；已完成、已驳回不计数。点击数字进入该分类全部提议，状态和本人被驳回记录规则沿用商品弹窗。无未完结提议时按钮仍可使用，仅隐藏数字。
- 数量在切换系列、创建、重提、删除、窗口恢复焦点和每分钟时更新；过期响应不覆盖新系列，失败显示重试，不伪装成零条。
- 保留 `mall.menu`、真实用户/代理身份、开发管理服务端业务授权与审计。系列表单将 dirty/busy 交给宿主导航保护，并保护刷新和关闭。

## 验证与预览

```bash
.local/venvs/maijie-mall-py310/bin/python apps/maijie-mall/backend/manage.py test maijie_mall_api.test_product_series_requirements maijie_mall_api.test_product_requirements maijie_mall_api.test_product_requirement_overview
node --test apps/maijie-mall/frontend/src/utils/productFeedback.test.js
node --test apps/maijie-mall/frontend/src/utils/productSeriesFeedback.test.js
node apps/maijie-mall/frontend/scripts/product-series-proposals.browser.mjs
node apps/maijie-mall/frontend/scripts/category-proposals.browser.mjs
npm --prefix apps/maijie-mall/frontend run build
```

浏览器脚本使用隔离 Vite、模拟接口及合成数据；分类脚本支持 `PLAYWRIGHT_MODULE`、`CHROMIUM_PATH`、`SCREENSHOT_DIR`、`MALL_TEST_CACHE_ROOT`。覆盖 1440/1024 桌面一级至四级入口、固定分类及祖先路径、分别创建和数量刷新、390 手机回归、父子及同名路径隔离、失败草稿、创建幂等与附件续传、驳回重提、键盘及未保存保护、商品原入口。

统一预览：[打开迈杰商城工作区预览](https://oa.hzmaijie.com:4433/__preview/start?app=maijie-mall)，选择产品系列查看。预览继续连接正式 API。用户确认预览后，已于 2026-11-04 发布生产。

## 生产发布验证（2026-11-04）

- 版本 `20261104-031235`，基于原生产镜像叠加本功能，仅更新商城前后端，其他 90 个运行容器保持不变。
- 发布前已备份 PostgreSQL 数据与旧前后端镜像，验证数据库归档可读；本功能无数据库结构迁移。
- 后端相关 26 项测试通过；候选版本系列流程回归通过；编译后候选版本及生产页面均通过 1440、1024 和 390 宽度检查。浏览器接口全部模拟，未创建真实业务提议。
- 系列弹窗使用平台层级 170，宿主未保存确认可正常显示在其上方；确认继续编辑后保留草稿。
- 前后端容器均 healthy，公网 readiness 为 200，页面及入口静态资源与候选镜像逐字节一致，未登录系列查询返回 401。
- 发布证据与回滚备份索引保留在 `.runtime/mall-series-release-20261104-031235/deployed.json` 和同目录 `backup.json`。

## 各级入口扩展正式发布（2026-11-20）

一级、二级、三级、四级分类的顶部提议入口及独立统计已上线。候选实际镜像和正式页面均通过 1440/1024/390 浏览器验证，业务 API 全部模拟，未创建真实提议；公网资源、健康及匿名权限检查通过。无迁移，保留已发布搜索后端。证据和旧镜像恢复步骤见 [008](operation-log/records/MJ-20261120-008.md)。
