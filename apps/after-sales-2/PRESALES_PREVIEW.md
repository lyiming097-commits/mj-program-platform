# 售前项目列表预览

2026-11-02：用户已确认统一预览通过，前端正式发布完成；此前发布的四阶段过滤后端保持不变。本机备份与前端回滚镜像已保留。统一前端预览入口：

`https://oa.hzmaijie.com:4433/__preview/start?app=after-sales-2`

使用已登录的平台系统管理员账号，进入「售前服务 / 项目列表」。预览前端读取当前工作区源码；列表、详情和编辑均访问正式 `/api/after-sales-2/`，沿用原登录、CRM 可见范围、业务权限和审计。编辑、上传等操作会实际生效。

## 列表范围

- 列表在数据库计数和分页前，将 CRM 项目限制为「方案渗透、标前准备、挂网投标、中标待签」。独立本地项目继续保留。
- 阶段选框固定四个 CRM 阶段；「无 CRM 阶段」用于独立本地项目。同步及统计仍保留原有阶段范围。
- 桌面省份和多阶段筛选继续沿用当前实现，多个阶段取并集，与省份等其他条件取交集。
- 前端使用分页缓存 `mj-after-sales-2:presales-pages:v3`，不复用四阶段过滤发布前的列表缓存。
- 原独立预览容器和 `18162` 列表转发已撤下，前端不再使用专用预览 API。

## 本机备份与发布核验

按用户要求，本次备份保存在本机：

- Auth 数据库：`backups/apps/auth/auth-db-20261102-054614.dump`。
- 迈杰服务2发布前数据库：`backups/apps/after-sales-2/after-sales-2-db-20261102-060043.dump`。
- 发布前附件：`backups/apps/after-sales-2/after-sales-2-uploads-20261102-060043.tar.gz`；本次另存附件快照 `after-sales-2-uploads-20261102-060946.tar.gz`。

数据库归档通过 `pg_restore --list`，附件归档通过 `tar -tzf`。本次未执行数据库恢复。

核验时发现另一个已在运行的 `app-deploy.sh after-sales-2 server.env.docker` 任务；等待其完成后，日志确认 `App deployed: after-sales-2`。该任务同时更新了前后端，本次未重复执行发布。正式后端的 `views.py` 与工作区 SHA-256 一致：

`0c5f02a8ab685c45ebea5a3af37b532470eee9a6e4cb9608b996ac1fa76b8b3a`

实际发布镜像使用断网、SQLite 隔离运行 CRM 来源相关测试，59 项通过；正式数据库无待执行迁移。正式健康接口返回 200，匿名项目列表仍返回 401，未放开预览权限。

## 用户确认后的正式前端发布

- 正式入口：`https://oa.hzmaijie.com:4433/after-sales-2/`。已进入统一预览的浏览器，先打开 `https://oa.hzmaijie.com:4433/__preview/exit` 退出预览，再进入正式入口。
- 本次仅构建并更新 `after-sales-2-frontend`，沿用现有正式 Compose 配置和平台发布锁。后端、Auth、网关、门户容器未变。
- 新前端镜像：`sha256:1e833b31013a29724ed5357024d19764f6cf82ec224a0557dcdc69175ca54139`。
- 回滚镜像：`mj_program/after-sales-2-frontend:rollback-20261102-062254`。
- 正式入口 HTML 和主 JavaScript 的内容与新镜像一致；构建产物已确认包含四阶段选项及 v3 分页缓存，不含独立预览 API。前端容器健康，两域名后端健康接口均返回 200。
- 发布证据：`.runtime/after-sales-2-frontend-release-20261102-062254/release-verification.json`。首次核验因宿主 Python 缺少 HTTPS 支持而自动回退成功，改用 curl 后重新发布及核验通过。

## 验证

```bash
node --test apps/after-sales-2/frontend/tests/crmPresales.browser.test.mjs
npm --prefix apps/after-sales-2/frontend run build
```

浏览器回归 2 项及前端构建通过。浏览器回归使用模拟 API 和隔离登录上下文，覆盖四阶段选项、分页、省份和多阶段筛选、详情操作及缓存身份隔离。用户已确认统一预览验收通过；正式发布后完成静态资源和接口核验，未使用脚本执行生产账号的业务写操作。
