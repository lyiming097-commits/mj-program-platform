# 跨日顺延：复用次日位置并合并携带路径

日期：2026-10-15。范围仅为任务管理 1.0 后端跨日顺延；保留现有界面、主动显示规则、任务状态和来源权限。

## 最终规则

1. 从源日找出尚未完成、符合开始日期条件的任务。
2. 按任务 ID 判断目标日是否已有位置，不按标题判断。已有任务保持目标日的父级、下级和排序，不从源日再新增一份。
3. 仅为目标日缺少的任务补齐递归下级与必要父路径；共享的源标签或祖先只新增一次，保留分叉。
4. 父路径和递归下级遇到目标日已有任务均复用已有位置。沿父路径找到最近的已有任务后，只补它下面缺少的部分，不再复制上方祖先。
5. 目标日已有的多个引用不清理、不挪动；优先由主位置承接新增下级，其余按稳定顺序选择。新增下级追加在原有下级之后。

例如源日为 `1 → 2 → A（已完成）→ B（已完成）→ C（未完成）`，目标日已有 `安排 → B`，顺延结果为 `安排 → B → C`。B 的完成状态和原位置不变，不新建旧路径 `1 → 2 → A → B`。

标签复制后取得新身份，两天修改互不影响；同名但身份不同的标签不合并。同一源日任务的多个引用合并携带其子分支，不制造重复任务或循环。任务内容仍共享原 `TaskItem`，不会硬复制业务任务。

## 边界

- 目标日已保存的任务位置及固定计划日期产生的位置参与去重。因日期切换才出现的“今天未完成”动态位置不能提前挡住本次顺延；隐藏占位标记本身也不算已有位置。
- 无开始日期时，不用预计完成日期作为顺延门槛；无日期任务也可携带已有安排的分支。实际开始日期晚于源日的任务不提前顺延。
- 继续按个人工作来源、当前负责人及已有日期可见性限制处理任务；不扩大权限。
- 继续使用原事务、工作区锁、用户锁和顺延游标，失败回滚、重试不重复新增。
- 只改变此后执行的顺延；不回放已完成的游标、不批量重写历史快照，也不清理旧版已生成的重复位置。
- 主动显示继续取“今天未完成＋固定计划日期＋实际完成／终止日”的并集。本次未改前端生产代码。

## 实现

- `backend/task_management_api/todo_rollover.py`：识别目标日已有位置、计算缺少任务、合并父路径和递归下级。
- `backend/task_management_api/todo_daily.py`：接入合并计划，只为缺少位置分配新身份，保留目标原有安排；无开始日期不再使用预计完成日期阻挡顺延。
- `test_todo_daily.py`、`test_timeline_periods.py`、`test_todo_node_actions.py`：覆盖新规则并更新旧版重复追加的预期。
- `frontend/tests/timeline-rollover-merge.browser.test.mjs` 与对应 fixture：使用隔离数据库运行真实后端顺延得到的快照，验证真实前端投影与页面。

无新增数据库字段或迁移。

## 验证结果

后端专项测试共 62 项：61 项通过，1 项 PostgreSQL 并发锁测试因本轮使用隔离 SQLite 而跳过。覆盖 ABC 去重、共用标签、最近已有祖先、已有递归下级、同名不同身份、多引用合并、循环防护、隐藏占位、无日期、未来开始、迟到处理、失败重试及历史隔离。不能将此结果视为本轮已完成 PostgreSQL 并发验证或全系统回归。

```bash
docker run --rm --network none \
  --mount type=bind,src=/usr/local/mj_program_platform/apps/task-management/backend/task_management_api,dst=/app/task_management_api,readonly \
  -e DB_ENGINE=sqlite --entrypoint python \
  mj_program/task-management-backend:server manage.py test \
  task_management_api.test_todo_daily \
  task_management_api.test_timeline_periods \
  task_management_api.test_todo_node_actions --noinput
```

浏览器验证：

- 主动显示日期回归通过。
- 新顺延浏览器用例通过，确认 C 挂到次日已有 B 下，B 仍已完成、C 仍进行中，只显示两张任务卡，刷新后保持。
- 新用例首轮计数断言使用了不存在的 DOM 属性；修正测试定位器后重跑通过，未为此修改产品代码。
- 补充投影检查通过：B 只有固定计划日期位置、没有显式保存位置时，C 仍可挂在 B 下。
- 页面截图已人工核对；后端 Django `check`、`makemigrations --check --dry-run` 和镜像构建通过。

## 部署结果

已部署 `task-management-backend`、`task-management-timeline-worker`，两者健康；前端和数据库容器未重启。数据库备份已通过归档目录校验，生产 `migrate --check` 通过，没有待应用迁移。页面 `/task-management/` 及 `/api/task-management/health/live`、`/api/task-management/health/ready` 检查通过。

- 新后端／顺延服务镜像：`sha256:991c3f968d0cbe28d27bd8b4c449f800ff065e0ed4f58af6e1ad5a1ae75b1532`
- 原镜像保留：`sha256:324b67194bb9e19d7a94b1b9496b36e92969d4cd28b6c143c18c2b4253270659`
- 本机验证记录目录：`.local/task-rollover-merge-NvbzkY/`。
- 后端结果：`backend.log`；浏览器结果：`browser.log`、`browser-merge.log`；截图：`browser.png`；构建与部署结果：`build.log`、`deploy.log`、`deployed.json`。

本机数据库备份及运行日志不属于应用交付物，不提交到 Git。
