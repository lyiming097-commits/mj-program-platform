# 异常审核直接修改验收

桌面方案详情存在工作草稿时，允许打开已保存版本的异常审核；弹窗明确显示对应版本及草稿不参与审核。授权岗位通过原有修改接口单独保存说明，无需生成方案新版本，其他岗位的内容、作者和时间保持不变。当前说明即使不再命中异常规则，也继续返回修改能力。

原有岗位权限、已保存内容校验、审核 revision、操作历史、撤销和历史版本限制保持有效。未填写且无异常的版本仍不新增审核；真实方案内容变化后的失效记录仍须重新审核。

## 验证结果

- Django `check` 通过。
- `test_solution_anomaly_reviews` 与 `test_internal_crm_amounts` 共 82 项，80 项通过；2 项需要 PostgreSQL 行锁的并发用例在隔离内存 SQLite 下跳过。旧 revision 拒绝覆盖、岗位越权、代理身份与操作历史等用例通过。
- 新增财务连续修改回归：同一审核记录、同一方案版本、产品价格及工作草稿逐字段不变，其他岗位内容、作者和时间逐字段不变，每次修改追加审计。
- 新增异常规则不再命中时的回归：授权账号可修改已有说明，无权账号仍拒绝，CRM 异常结果保持正常。
- 浏览器回归覆盖 1440／1024 桌面宽度，以及 390 手机入口隔离；工作草稿下修改、其他岗位保留、财务权限、重新打开继续修改、失败重试、离开保护、保存中保护、409 冲突及既有填写／撤销流程均通过。浏览器全部使用模拟业务接口。
- 前端生产构建通过，保留既有依赖注释及大分块提示；未执行部署或生产数据写入。

截图：[当前版本修改财务说明](edit-with-working-draft.png)。截图中的账号、项目及审核内容为隔离测试数据。

## 预览与发布边界

[统一前端预览](https://oa.hzmaijie.com:4433/__preview/start?app=maijie-mall) 从工作区读取前端，服务健康检查正常，未登录访问保持 401 登录引导。未使用真实账号执行生产审核。

用户确认后，商城前后端已于 **2026-11-11 09:55:02（北京时间）正式发布**。统一预览继续使用生产 API；工作草稿下直接修改及系统已无异常时修改已有说明均已上线。

复现命令：

```bash
.local/venvs/maijie-mall-py310/bin/python apps/maijie-mall/backend/manage.py check
.local/venvs/maijie-mall-py310/bin/python apps/maijie-mall/backend/manage.py test maijie_mall_api.test_solution_anomaly_reviews maijie_mall_api.test_internal_crm_amounts --noinput
PLAYWRIGHT_MODULE=/tmp/mj-mall-viewport-tools/node_modules/playwright/index.mjs CHROMIUM_PATH=/home/h3c/.cache/ms-playwright/chromium-1228/chrome-linux64/chrome node apps/maijie-mall/frontend/scripts/solution-anomaly-review.browser.mjs
npm --prefix apps/maijie-mall/frontend run build
```


## 正式发布

[正式商城入口](https://oa.hzmaijie.com:4433/maijie-mall/)。最终镜像通过 PostgreSQL 17 的 **87 项回归，0 跳过**，包括本次两项数据库行锁并发测试，以及一并发布的 CRM 产品明细批量查询优化。Django check、迁移遗漏检查和 Nginx 配置检查通过，无数据库迁移。

最终打包前端在 1440／1024 桌面尺寸验证财务修改、无系统异常时的修改入口、其他岗位与原版本保留、保存后重新打开。正式 HTML、入口及方案／审核弹窗资源逐字匹配发布镜像，正式后端 203 个 Python 文件哈希匹配构建快照。前后端健康、公开就绪接口 200、匿名审核请求 401；运行配置、数据库迁移状态及其他容器保持一致。

发布前已验证数据库归档、回退镜像和源码备份及 SHA-256。备份目录：`/usr/local/mj_program_platform/backups/apps/maijie-mall/anomaly-edit-20261111-015110`。本次无附件或生产业务数据写入；实际编辑行为通过隔离数据库与模拟浏览器 API 验证。

证据：[上线检查](release-checks.json) · [最终镜像检查](release-candidate-checks.json) · [87 项 PostgreSQL 回归](release-backend-regression.log) · [打包页面回归](release-browser-checks.json) · [打包页面截图](release-desktop.png)。
