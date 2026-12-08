# 方案模板 Excel 导出

公司／个人模板使用 `GET /api/maijie-mall/exports/solution-templates/{id}`。模板编号不再传给普通方案导出接口，避免找不到同号方案、读取同号方案或错误校验方案草稿。

接口同时校验模板阅读权限、模板可见范围和 `solution.export`。个人模板仅本人可见；公司模板允许有导出权限的读者导出。请求 `use_working_draft=1` 时读取当前用户的模板草稿，并按模板及草稿的 `_draft_revision` 检查冲突；没有个人草稿时导出已保存模板。不会读取其他用户的草稿，不创建方案或新版本，不改写模板和草稿。

模板与普通方案复用工作簿生成逻辑，保留最小／完整字段、方案／招标／投标参数、产品顺序、数量、教室配置、辅助费用和 Excel 公式。普通方案继续使用原接口和自身的草稿校验。

验证命令：

```bash
python manage.py test maijie_mall_api.test_solution_template_exports
node apps/maijie-mall/frontend/scripts/solution-template-export.browser.mjs
node apps/maijie-mall/frontend/scripts/solution-reorder.browser.mjs
npm --prefix apps/maijie-mall/frontend run build
```

Python 检查在商城后端环境运行。真实接口浏览器脚本复用隔离附件夹具，在本机回环地址运行合成用户及独立 SQLite，支持 `MALL_TEST_PYTHON`、`PLAYWRIGHT_MODULE`、`CHROMIUM_PATH`、`MALL_TEST_OUTPUT`；不使用生产账号、凭据或数据库。

无数据库迁移。前后端已于 2026-11-10 17:34:57（北京时间）一起正式发布，统一前端预览继续连接生产 API 并保留现有权限。正式环境已完成资源、路由、权限边界与健康检查；Excel 下载内容以隔离接口联调和最终镜像 PostgreSQL 回归作为验证证据，详见 [发布记录](verification/template-export-2026-11-10/README.md)。
