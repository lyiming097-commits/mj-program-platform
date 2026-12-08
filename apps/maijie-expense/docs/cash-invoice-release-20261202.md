# 现金/CMB 电子发票规则发布（2026-12-02）

已于 2026-12-02 10:34:40（北京时间）正式发布配套前后端。Portal 入口为 `/maijie-expense/release-20261202-cash-invoice/`。正式入口、192 个线上静态资源哈希、缓存策略、旧资源保留、后端能力和服务健康检查全部通过；登录访问控制正常，其他应用容器及 Auth 注册配置未变。统一预览健康，继续使用同一已发布后端，CMB 无票提交无需退出预览。

发布范围：现金必须提供电子发票，CMB 选填；申报、部门审批、财务初审、财务复审、付款确认及展开明细同步表头星号，无票单元格保留灰色“无”。提供发票时继续执行原有票面、购买方、抵扣与重复校验，切换科目保留已有票据及金额。

采用上次正式发布 `manual-net-release-20261201` 的隔离源码，纳入本次 24 个源码/测试文件差异；后端镜像仅覆盖 8 个业务文件。`views.py` 仅增加 `expenseCashInvoiceVersion: 1`，未夹带工作树中尚未发布的 OFD/OCR 变更。无数据库结构变更或历史业务数据改写。

验证：
- 46 项前端工具测试通过。
- 88 项隔离 PostgreSQL 测试通过，包含 10 项现金/CMB 场景及 3 项并发测试，无跳过；完整迁移、Django 系统检查、迁移差异检查通过。
- 首轮合并执行时两个并发用例受 `TransactionTestCase` 清空迁移初始申报权限影响，原始失败日志保留为 `backend-combined-first.log`。并发用例分别在全新迁移数据库中执行后全部通过，未修改测试断言、权限代码或生产数据。
- 最终构建产物通过 11 组浏览器场景：3 组申报视口及 8 组审核视口/节点；包含现金/CMB/现金切换、灰色空票据、文件预览、已有金额保留及手机页面回归。接口使用隔离 mock，未写入真实业务单据。
- 保留旧页面 HTTP 缓存后，经新 Portal 路径正确加载新版本；老静态资源继续保留。
- 标准前端构建及配置预检显式使用 `server.env.docker`；25 个平台 manifest 检查通过（全平台静态检查跳过 Secret，发布另对目标 App 检查 Secret 权限）。

备份、回滚配置、精确发布源码、镜像和验证证据：`backups/apps/maijie-expense/cash-invoice-release-20261202/`，位于 mergerfs 备份池；写入前核验四个 XFS 分支。私有 Compose 配置不作外发。

需要回滚时执行：

```sh
python3 backups/apps/maijie-expense/cash-invoice-release-20261202/release.py rollback
```

回滚恢复本次前后端镜像和入口，保留上线后业务数据；脚本会拒绝覆盖后续版本。数据库备份仅供独立恢复，不由常规回滚自动回灌。

已打开的编辑窗口应先保存，再刷新或重新打开报销模块；不会强制刷新未保存内容。

镜像：

- `mj_maijie_expense_frontend`：`sha256:880a2b53012872e619a8bf9a4ccf31103ac7abe006e43f02b1767a7e5022b1bf`
- `mj_maijie_expense_backend`：`sha256:1a538120a9222aa95de12e839a099051d4be9d8dd2a8fe0e4f6e348f8ed6679e`
