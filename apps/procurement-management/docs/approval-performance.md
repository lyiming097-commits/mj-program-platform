# 接单审批性能排查与修复

验证日期：2026-11-04。本地开发网关 `127.0.0.1:18081`，采购开发库 66 张任务。

## 原因

接单审批 `POST tasks/{id}/review` 本身约 0.2 秒。前端成功后等待整个工作台重新加载，任务列表又逐张、逐产品读取来源、设置、BOM、车间进度和仓储反馈，导致提交按钮持续显示处理中。

Auth 目录读取一次约 0.041 秒，最慢单条 SQL 约 0.008 秒；主要瓶颈是重复查询与全量刷新。

## 修复

- 任务列表先执行原有权限、账套过滤和分页，再批量读取当前页所需关联。返回完整投影，保留来源签名、审批轮次、个人接收摘要、进度、时效和财务字段脱敏。
- 读取过程中复用现有 `settings_read_scope()`，同一请求不重复解析公共设置。产品进度已经算出时直接用于生成进度字段。
- 审批、接收、申请退回复用 POST 返回的完整任务及来源，更新当前工作台，保留账套、表格设置、业务设置和关联生产单，并使受影响产品的预览状态失效。身份变化的过期响应继续丢弃。
- 来源关联多张任务时仍走全量刷新，以重新读取其他任务的状态和来源签名。响应不完整时同样保留刷新路径。
- 批量读取对象只用于本次 GET；写入服务继续读取数据库中的锁定对象，不使用跨请求缓存。

## 实测

| 环节 | 修复前 | 修复后 |
| --- | --- | --- |
| 审批 POST | 0.205 秒、67 次 SQL | 0.189～0.212 秒、65 次 SQL |
| 66 张任务列表（Django view + render） | 5.435 秒、2718 次 SQL | 0.889～1.010 秒、29 次 SQL |
| 开发网关实际 HTTP 列表 | 5.069 秒 | 0.868 秒 |
| 列表响应大小 | 2,393,966 字节 | 2,393,966 字节 |

只读比较开发库全部 66 张任务：批量列表与重新查询每张任务的完整详情逐字段相同。审批计时在事务中执行后强制回滚，并核对任务版本、状态及负责人未改变；未留下验收业务记录。

## 回归

- `business_tests/test_task_read_performance.py`：1 张与 6 张任务的查询增长预算；列表与详情、岗位与账套范围、审批和接收签名；BOM 最新版本、车间任务、装配目标、当前仓储反馈、检验和附件等价性。SQLite 与隔离 PostgreSQL 均通过。
- 隔离 PostgreSQL 的性能、接单审批及审批/来源修改并发回归共 20 项通过，测试库执行后删除。
- 另通过 2 项 PostgreSQL 接收并发回归；浏览器验证多人分批接收、退回修改后重提再审批，以及系统管理员合同下单。列表更早呈现后，下单回归使用实际点击等待业务设置加载及按钮可用，不对刚出现的按钮立即断言启用。
- `approval-refresh.integration.test.mjs`：真实审批 POST，阻塞后续列表 GET，验证审批通过和退回在 POST 返回后 1.5 秒内关闭提交窗口、没有全量列表请求，并可查看最新审批历史。2 项通过。
- `task-response-state.test.js`：局部更新同步来源状态、负责人及版本，保留其他工作台状态；共享来源保留刷新路径。通过。
- 后端业务回归曾运行 339 项（308 通过、31 项因 SQLite 条件跳过）；前端单元回归 192 项及新增状态回归通过。前端构建、Django check、`appctl check --skip-secrets` 通过。此处计数对应执行时工作树；未将其表述为全部 PostgreSQL 或全部浏览器用例通过。

运行新增回归：

```bash
DB_ENGINE=sqlite SQLITE_NAME=:memory: .local/venvs/procurement-management/bin/python \
  apps/procurement-management/backend/manage.py test \
  procurement_management_api.business_tests.test_task_read_performance --noinput

cd apps/procurement-management/frontend
PROCUREMENT_TEST_PYTHON=/home/silas/mj_program_platform/.local/venvs/procurement-management/bin/python \
  node --test tests/approval-refresh.integration.test.mjs
node --test tests/task-response-state.test.js
```

仅修改采购 App，未部署、未改变业务审批规则或数据库结构。现有列表仍返回完整详情；后续数据规模显著增长时，应另行评估列表投影及按需读取，不能将本次 66 张任务的结果视为无限数据规模保证。
