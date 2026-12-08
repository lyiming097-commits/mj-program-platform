# 生产办理候选读取事务错误修复

**正式状态：2026-11-26 15:44:17（北京时间）已纳入 `all-pending-20261126-070929` 配套发布。** 详见[正式发布记录](deployment-all-pending-20261126-070929.md)；下文测试和预览描述保留开发时点事实。

日期：2026-11-26。状态：源码修复、隔离 PostgreSQL 验证及正式配套发布完成。仅修改采购后端，无前端或数据库模型变更。

## 问题与修复

点击生产办理、选择车间后，`GET /workshops/production-sheet-candidates?selectionOnly=true` 在自动提交模式调用 `require_mutable()`。该函数申请 `SELECT ... FOR NO KEY UPDATE`，而正式后端未启用 `ATOMIC_REQUESTS`，因此抛出 `TransactionManagementError: select_for_update cannot be used outside of a transaction`，返回 500。

原有业务测试继承 Django `TestCase`，隐式事务掩盖了实际请求的错误。新增测试继承 `TransactionTestCase`，明确检查自动提交、无事务及 `ATOMIC_REQUESTS=False`。修复前，钣金／木工、单条／多条四种选择均复现同一异常。

- `tasks/mutation_guards.py` 提取共用状态检查，增加只读 `require_mutable_state(task=...)`。候选读取继续核对归档及仓储处理中状态。
- `workshops/production_sheets/views.py` 的候选 GET 使用只读校验；权限、具体账套及所选来源校验沿用既有规则。
- 写侧 `require_mutable()` 保留原有任务行锁、固定锁定顺序、仓储状态、归档与辅费确认保护。保存和下发继续在事务内重新读取并校验，不依赖先前候选读取结果。

未给 GET 套用大事务；未变更响应结构、业务事实、权限配置或运行服务。调用检查仅发现此处 GET 直接调用写锁校验，未扩大修改其他业务入口。

## 验证

使用本轮专用 PostgreSQL 17.4 容器及独立测试数据库，未连接正式业务库写入。全链迁移成功，至冻结源码已有 `0119`；这些既有迁移不是本次新增内容。

新增 6 项 PostgreSQL 自动提交回归全部通过：

1. 钣金／木工、单条／多条候选精确返回；SQL 中无写入、写锁或人为开启事务。
2. 已归档任务继续拒绝。
3. 所有活动预留状态及账套切换状态继续拒绝。
4. 管理员、主管、采购人员、代理、无岗位及停用账套保持既有授权结果。停用账套在候选查找阶段返回 404。
5. 读取候选后发生归档，保存仍返回 `ARCHIVE_IMMUTABLE`，不产生任务单。
6. 写侧保护仍实际申请 PostgreSQL `FOR NO KEY UPDATE` 行锁。

扩展运行候选、批量编制、任务单、下发、并发及归档共 49 项：44 项通过、5 项失败。通过项包含新增 6 项、重复来源并发争抢、幂等重放和租约恢复。5 个失败均在只撤销本次两处运行代码修改的隔离副本上复现，失败位置及结果一致：

| 既有失败 | 现象 |
| --- | --- |
| `test_save_replay_snapshot_edit_and_export_do_not_advance_execution` | Excel 原断言要求到料单元格为空，实际显示后台计算提示 |
| `test_saved_arrival_date_is_preserved_in_export` | 原手填到料日期断言与当前返回不一致 |
| `test_cancelled_and_external_execution_cannot_masquerade_as_unissued_drafts` | 原来源候选过滤断言与当前返回不一致 |
| `test_material_shortage_does_not_block_printing_or_formal_issue` | 调用已关闭本地下达入口，返回 410 |
| `test_unconfigured_draft_can_save_and_export_in_either_workshop_without_execution` | 调用已关闭本地下达入口，返回 410 |

上述既有失败继续记录至 `PM-TEST-003`，需要按当前自动到料、来源和任务单移交契约核对；本轮不据旧断言调整业务规则，不能声称扩展套件全部通过。

Django `check` 通过，`makemigrations --check --dry-run` 显示无变更。验证使用冻结后端源码，共 943 个文件；核对工作树时冻结文件无漂移。没有前端修改，本轮不重复前端构建或将模拟页面测试作为真实后端验收。

## 证据与交付边界

日志及源码摘要在 [证据目录](evidence/production-candidate-autocommit-20261126/)，冻结验证源码位于仓库 `.runtime/production-candidate-guard-20261126/verification-source/backend/`，仅用于隔离验证，不是回滚备份。

配套后端及同镜像 worker 已正式发布。后续 P1：使用正式授权会话核对生产办理真实链路。统一前端预览继续连接正式 API；未创建生产测试业务或恢复历史大表清理。

本次无新增业务实现技术债务、临时权限豁免或数据一致性妥协。既有测试契约核对为 P2，沿用 `PM-TEST-003`；发布已完成，正式授权会话验证仍属后续交付步骤。
