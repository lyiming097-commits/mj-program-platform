# 已阅配套后端发布（2026-11-13）

用户明确要求“发布配套后端”，于 2026-11-13 11:22（北京时间）完成报销后端发布。“已阅”状态现在可保存；关闭当前单据详情再重新打开即可读取新能力，不必发布正式前端才能在统一预览使用。

## 上线内容

- 启用逐笔已阅接口及 `itemReviewSupported: true`。保存、取消、问题撤销、节点／轮次隔离、版本冲突、代理审计和当前审批人权限沿用已验证实现。
- 应用 `0018_expense_attribution` 和 `0019_expense_item_reviews`。已阅迁移依赖归属迁移；此前费用归属／CRM 项目保存也一并启用，会话能力为 `expenseAttributionVersion: 1`。已有页面如需读取新的归属能力，先保存当前编辑内容再刷新。
- 以原线上识别后端为基础，仅替换本次所需的 11 个文件（业务、迁移及测试），继续保留出行日期、税额计算与 `invoiceTaxRulesVersion: 2`。
- 正式前端入口仍为 `/maijie-expense/release-20261112-detail-improvements/`；新字段、图标和布局继续在统一预览中。运行配置、网关配置文件和其他容器未更换，网关只完成配置检查与热重载。

统一预览：<https://oa.hzmaijie.com:4433/__preview/start?app=maijie-expense>。

发布镜像：`sha256:75ba31fb28036fcf4ff3f9485a36ecb909a29e666212819549222f764924d1dd`。

## 验证

- 候选镜像 SQLite 全量回归：240 项，237 通过、3 项 PostgreSQL 专用并发检查跳过；系统检查、模型／迁移一致性检查及原识别计算检查通过。
- 独立 PostgreSQL 17.4 全量回归：240 项全部通过，无跳过。检查中发现两个旧并发用例缺少已必填的费用说明，补齐测试数据后重跑；原有并发结果断言保留。
- 从本次生产备份恢复到无外网、无开放端口的临时 PostgreSQL 容器，完整演练从 0017 升级至 0019。逐列校验原 10 张业务表的行数及内容哈希，升级前后一致。
- 在隔离数据库验证旧后端回退兼容：保留新增表和数据，为旧 ORM 不会发送的三个非空归属字段设置数据库默认空串后，旧后端可读取及新增费用。合成验证数据仅用于临时库并回滚；临时容器已清理。
- 正式上线检查运行镜像和 11 个文件哈希、数据库迁移状态、已阅路由解析、真实单据的只读序列化能力、就绪接口 200，以及匿名会话／单据／OCR／已阅接口 401。生产读取检查置于只读事务；没有创建测试报销单或替真实审批人点击已阅。
- 后端健康、统一预览健康。比较发布前后容器 ID／镜像／启动时间，除报销后端外均保持一致；平台运行配置及正式前端入口哈希不变。

## 备份和回退

备份与证据：`backups/apps/maijie-expense/item-reviews-backend-20261113-release/`，实际位于 `/dev/sda` XFS，UUID `b6a8a116-d267-4755-b300-758729d7750b`。写入前已核对挂载，文件权限限制在发布目录内。

- `previous/expense-before.dump`、`previous/expense-prepublish.dump`：准备及切换前数据库备份，均通过归档目录验证；前一份还完成隔离恢复及迁移演练。
- `previous/media.tar.gz`：附件备份，压缩包逐文件读取检查通过。
- `previous/backend-image.tar`、`previous/maijie_expense_api/`：旧镜像和对应旧源码；`rollback.private.json` 保存原服务配置，不对外分发。
- `source-changes.json`、`prepared.json`、`result.json` 记录来源、备份哈希、发布镜像及线上验证；`postgres-validation.json`、`rehearsal-before.json`、`rehearsal-after.json` 和各检查日志保留隔离升级证据。

需要回退时，在确认没有后续后端发布后执行：

```bash
python3 backups/apps/maijie-expense/item-reviews-backend-20261113-release/release.py --rollback
```

脚本持有平台发布锁并核对版本；先保存回退前数据库备份，再为三个归属字段设置空串数据库默认值并恢复旧镜像、刷新网关。**不逆向删除 0018／0019，也不自动回灌旧数据库**，以保留上线后可能产生的归属与已阅数据。旧后端会暂时停止提供新功能；再次启用应使用已验证的新镜像。回退默认值只影响旧后端省略这些字段的新建请求，原有记录不被批量修改。
