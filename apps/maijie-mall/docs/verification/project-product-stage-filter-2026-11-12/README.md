# 项目产品统计阶段多选 · 2026-11-12

仅修改 `apps/maijie-mall/`：阶段列下方复用 `PlatformTableFilterMenu`，支持搜索、连续多选、清空、完成/外部点击应用及 Esc 取消。URL 保存 `stages`；筛选改变重置页码，和其他条件取交集，汇总及来源明细使用同一范围。按产品汇总的“更多筛选”也可维护阶段，编辑产品行时禁止修改筛选。

后端增加可见方案范围内的阶段选项和分页前筛选；相同显示名称的历史阶段编码合并，包含自定义与未设置阶段。未新增数据库迁移。前端兼容当前生产 API，通过原有权限内的项目摘要转换筛选项目；不修改 Auth、门户、共享组件或平台配置，不部署任何服务。

- 后端：`PYTHONPATH=packages/platform-backend DB_ENGINE=sqlite SQLITE_NAME=:memory: .local/venvs/maijie-mall-py310/bin/python apps/maijie-mall/backend/manage.py test maijie_mall_api.test_project_products --noinput`。34 项，31 项通过，3 项现有数据库锁用例因 SQLite 能力跳过。覆盖分页前筛选、全量汇总、多选并集、其他筛选交集、来源明细、历史编码、空值和不可见项目。见 [日志](backend.log)。
- 前端：`npm run build` 通过；保留既有依赖注释与大包提示。见 [日志](build.log)。
- 浏览器：`frontend/scripts/project-products.browser.mjs` 通过。1440×960、1024×768 和手机 390×844；阶段多选专项覆盖新旧 API、连续勾选完成、Esc 取消、搜索、刷新恢复、空交集、分页复位、报价汇总及产品来源明细。既有行编辑、错误/409、未保存保护、权限和手机页面检查通过。见 [结果](browser-results.json) 与 [日志](browser.log)。
- 统一前端预览服务健康正常，商城预览入口匿名请求返回 401 登录提示。当前工具没有已登录预览会话，实际交互截图来自真实 Vue 页面与隔离模拟 API，未写入生产业务数据，未声称完成登录账号的生产数据验收。

截图：[阶段多选](stage-multiselect-current.png)、[正式旧接口兼容](stage-multiselect-legacy.png)、[1024 页面](details-1024.png)。

[进入统一前端预览](https://oa.hzmaijie.com:4433/__preview/start?app=maijie-mall)，进入“项目产品统计”，在“阶段”列下方操作。预览仍沿用正式登录、业务权限与审计，正式发布等待用户确认。

用户随后确认正式部署，已完成发布，见 [上线验证](../project-product-stage-filter-release-2026-11-12/README.md)。
