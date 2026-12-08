# 订单合同金额及表单正式发布

2026-11-17 10:32（北京时间）按用户「部署」指令完成发布及线上验收。正式入口：https://oa.hzmaijie.com:4433/production-order-new/#/orders 。

本次上线包含：商机「我方金额」初始化、合同金额手动修改及持久化、金额大写/付款条款/PDF 同步、必填商机气泡勾选、列表单一新增入口、基础信息清晰度与未保存离开保护。初始化只作用于新增订单绑定/切换商机，不批量覆盖旧订单。登记关联合同计价的订单保持合同汇总规则。

## 发布及备份

执行标准命令 `bash scripts/app-deploy.sh production-order-new server.env.docker`，日志最终为 `App deployed: production-order-new`。按标准流程构建本应用前后端、更新维护进程，并刷新 Auth、Gateway、Portal 接入；没有重建其他应用镜像或清理孤立容器。保留工作树中的其他任务修改。

备份目录：`backups/apps/production-order-new/contract-amount-release-20261117-022734/`。写入前确认 `/dev/sda`、XFS、UUID `b6a8a116-d267-4755-b300-758729d7750b`，实际落在指定新盘。目录包含数据库 dump、附件、原前后端镜像、原后端源码、候选源码及共享构建依赖、原运行配置、SHA-256 清单和发布日志。数据库通过 `pg_restore --list`，压缩归档可读取。

原后端镜像：`sha256:64761262e15ff75e4f8f1bbe2d15b1e6c312a3ab7de254dde91e3e3f2b34ac46`；原前端镜像：`sha256:8d11f52053a69ac2326228c9a39098a2be7d0f71d35be1aad7fa844b60b048c7`。恢复时先核对目录中的容器镜像及运行配置记录；本次没有数据库迁移，不应为回退代码而覆盖上线后的业务数据。

没有指定交付基线，未编造 tag/commit 或把脏工作树打成差异发布包。

## 验证

- 发布前已有后端全套 444 项测试结果（442 通过、2 跳过，内存 SQLite），最后相关测试 86 项通过；前端构建、必填/金额回归、金额初始化回归、工作区和合同 payload 回归通过。详细范围见 [金额实现记录](order-contract-amount-2026-11-17.md)。未将 SQLite 结果当作 PostgreSQL 并发验收。
- 本次平台检查验证 23 个 manifest，包含 Secret 文件校验；Docker 前端构建成功，保留既有大分包提示。应用及 Auth、Gateway、Portal 容器健康，维护进程运行中。Django check 无问题，迁移计划为空。
- 正式后端 169 个应用/设置/平台认证 Python 文件逐个与源码核对一致。数据库 67 张表的记录数与发布前一致；4 个附件的 SHA-256 保持一致。
- 正式页面、live 和 ready 接口返回 200，未登录订单接口返回 401。公网 HTML、JS、CSS 与运行镜像逐字节一致。Docker 与本地构建仅共享组件绝对路径导致的 Vue scope 标识不同，按一一映射替换标识后 JS、CSS 全文一致。
- 使用正式页面资源重跑 `test:order-amount-initialization`，全部场景通过：无产品带入金额、详情加载禁用、产品延迟返回、手改并保存请求、切换商机、旧响应失效、零金额及无来源金额回退。API 全部由隔离 Mock 接管并设未模拟接口拦截，没有生产业务写入。测试带入 1,340,370.00 元，手改后保存请求为 1,250,000.50 元。
- 已核对正式资源的 1440 × 900 截图，金额、已选蓝底白勾和未选灰边均正确。截图、`online-amount-initialization.log`、`backend-verification.json`、`public-verification.json`、前后表计数和资源哈希清单位于上述备份目录。

没有使用真实账号代用户创建或修改线上订单；登录后的真实业务保存未执行。旧 `test:crm-parity-pages` 的七个串行阶段断言仍与当前八个并行业务入口不符，本次不宣称该广域脚本全量通过。
