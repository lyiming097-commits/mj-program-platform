# 项目产品统计验收 — 2026-11-11

状态：用户确认后，商城前后端已于 **2026-11-11 10:42:18（北京时间）正式发布**。项目产品统计接口已上线，统一预览继续使用生产 API。登录、代理及业务权限保持原规则。

## 结果

| 检查 | 结果 |
| --- | --- |
| PostgreSQL 17.4，新增统计 + 既有项目统计 | 27 项通过、0 跳过，6.028 秒 |
| 当前方案/历史版本/V0/待审核/已删除范围 | 通过；多个当前方案库全部计入 |
| 项目销售教室倍数、小数数量、产品销售、0 报价及 Excel 回退 | 通过 |
| 产品 ID、临时 ID、未匹配来源、选配、定制尺寸、旧定制结构 | 通过；选配价格和顺序不拆分同一配置 |
| 项目可见性、筛选选项、篡改 ID、代理有效身份、管理员范围、无权限/未登录 | 通过 |
| 明细与产品汇总、项目贡献、筛选后金额一致性 | 通过 |
| 查询数随 30 个新增方案/产品行增长 | 无逐行增长 |
| 2,002 条明细、每页 25 条 | 总额 20,065.00；只返回当前页，响应低于 35KB，不含大快照字段 |
| 真实应用路由、侧栏与页面，1440×960 / 1024×960 | 通过，浏览器无未捕获异常 |
| Tab 键盘切换、分页、浏览器回退、多选、项目贡献搜索、下钻返回 | 通过 |
| 过期响应、失败重试、无结果、生产接口未上线提示 | 通过 |
| 无菜单权限直接路由 | 拒绝访问且未发起统计请求 |
| 390px 直接访问 | 桌面内容隐藏；手机导航继续排除桌面专用入口 |
| 构建及 diff 空白检查 | 通过；保留现有大包提示，无构建错误 |
| 统一预览服务 | active，health `ok=true`；按访问启动商城 Vite |

## 截图

以下截图均为浏览器隔离验收中的测试数据，不代表生产业务记录。

- [项目产品明细，1440px](details-1440.png)
- [按产品汇总，1440px](products-1440.png)
- [项目产品明细，1024px](details-1024.png)
- [按产品汇总，1024px](products-1024.png)
- [浏览器结果](browser-results.json)

## 复现

从商城 backend 目录使用隔离 PostgreSQL 数据库运行：

```bash
python manage.py test maijie_mall_api.test_project_products maijie_mall_api.test_opportunity_statistics --noinput --verbosity 1
```

从仓库根目录运行：

```bash
PLAYWRIGHT_MODULE=/tmp/mj-mall-viewport-tools/node_modules/playwright/index.mjs CHROMIUM_PATH=/home/h3c/.cache/ms-playwright/chromium-1228/chrome-linux64/chrome SCREENSHOT_DIR=/usr/local/mj_program_platform/apps/maijie-mall/docs/verification/project-products-2026-11-11 node apps/maijie-mall/frontend/scripts/project-products.browser.mjs
npm --prefix apps/maijie-mall/frontend run build
```

后端测试使用单独创建的 `mall-project-products-test-pg` 临时数据库容器，不连接生产库；验收结束已移除。浏览器由本地 Vite 读取当前源码，所有 API 均拦截到测试响应；未向生产写入测试记录。

验收源码 SHA-256：

- `frontend/src/pages/ProjectProducts.vue`：`03b64fc41bef05e827dfb16bd0723bd229d7dfdf4ad324857a15150e34e8a5fe`
- `backend/maijie_mall_api/views_project_products.py`：`c30183ed17197f6e1eb79d51f3dd3dd850625eb7abb0b970df806ce0e2474712`

入口与完整口径见 [功能说明](../../project-products.md)。无模型迁移。既有无关工作树修改保持不变。


## 正式发布验证

待发布镜像通过 PostgreSQL 17 的 **114 项回归，0 跳过**，包含项目产品统计、既有项目统计、异常审核及 CRM 产品/金额接口。Django check、迁移遗漏检查和前端 Nginx 配置检查通过，无数据库迁移。最终镜像中的前端在 1440／1024 桌面、390 手机隔离浏览器中验证通过。

正式 HTML、入口及项目产品统计 JS/CSS 与发布镜像逐字匹配，正式后端 205 个 Python 文件与构建快照哈希一致。前后端健康、公开就绪接口 200、匿名统计请求 401。生产当前方案的 **5531 条产品记录**在只读事务下完成身份/配置及报价读取检查，用时 1.878 秒；未修改生产项目、方案、权限或审核记录。真实用户的登录交互未使用生产账号代操作，权限/筛选/界面流程通过隔离测试验证。

备份目录：`/usr/local/mj_program_platform/backups/apps/maijie-mall/project-products-20261111-023812`。数据库归档、回滚镜像、源码快照均已校验，并记录 SHA-256。运行配置、数据库迁移状态及其他容器保持一致。

证据：[上线检查](release-checks.json) · [最终镜像检查](release-candidate-checks.json) · [数据库回归](release-backend-regression.log) · [打包页面回归](release-browser-checks.json) · [明细截图](release-details-1440.png) · [汇总截图](release-products-1440.png)。
