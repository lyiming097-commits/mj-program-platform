# 任务系统深度审计修复（2026-11-08）

本轮按用户“直接修复”实施，并在用户明确“部署”后于 2026-11-08 正式发布 `audit-fixes-20261108-v1`，前端、API 后端与跨日 worker 同步更新。对应审计见 [深度检查报告](task-system-deep-audit-2026-11-08.md)。没有向生产写入测试任务、标签、脑图或权限数据，无新增数据库迁移或一次性数据整理。保留了工作树中其他人的修改。

## 运行时修复

| 问题 | 修复 | 验证 |
| --- | --- | --- |
| 单个用户顺延失败中断后续用户 | 每个用户独立捕获并记录异常；继续后续用户；存活心跳与单用户业务失败区分 | 注入第一个用户失败，第二个仍被调用；单次命令最终报告部分失败 |
| 深层 JSON 形成 500 | 任务、设置、文本脑图共用对象解析入口；捕获解码／递归／请求体过大异常，并限制嵌套深度 | 所有原异常输入探测转为受控拒绝 |
| NUL、未配对代理字符导致 PostgreSQL 写入失败 | 所有 JSON 键和值在进入业务处理前统一校验；中文、emoji、正常换行保留 | 创建／编辑／文本脑图异常请求拒绝，任务标题和版本未改变 |
| 新建视图保存成功后不自动切换，删除当前视图后切换被拦 | 等待管理保存状态结束并传递到导航层后再请求切换；保留原保存期间导航保护 | 浏览器执行新增、失败保留输入、删除取消／确认及后续切换 |

没有改动任务日期、主动／携带规则、来源权限、本体／引用和硬复制定义。

## 性能调整

- 任务转标签：数据库先筛出直接位置、引用、父路径和旧 assignments 中关联该任务的日期版本；仅加载和锁定这些版本，并加载这些版本涉及的任务。
- 重启任务：先按任务身份过滤日期版本，再分批读取；不把所有用户的日期 JSON 全部装入应用内存。
- 顺延：保持工作区 → 用户视图 → 游标锁顺序，每天的移动和游标更新在同一事务；完成一天后提交。失败后保留已提交日期，重试从游标继续。worker 每用户每轮最多处理 7 步；交互读取仍完整追赶；没有待顺延内容的空日期继续跳过。
- 限制：JSON 过滤没有增加数据库索引，数据库仍可能扫描候选 JSON；不能宣称此改动消除了全部数据库扫描。在外层业务事务中调用时，锁仍遵从外层事务边界。未做生产压测，不给出线上提速百分比。

## 回归体系修复

- 两个迁移测试改用隔离迁移测试基类，不再把主测试库留在 0068／0069；后续 PostgreSQL 并发测试不再因缺表报错。
- 更新每日独立安排夹具，验证跨日期布局隔离、外部任务不自动填日历、跨日服务器快照、重启、内容共享、创建和连续新增。
- 原共享日期规则用例中已失效的“未安排任务自动进日期”“标签自动铺到未来”“旧周次下拉”等断言替换为现行协议；不恢复已取消 UI。
- 四视图用例保留双屏、共享设置、剪贴板、详情草稿保护、位置定位、视图新增／失败／改名／授权／排序／隐藏／删除／滚动等流程。原“他人交办”独立页签和普通个人树夹具改为两个真实自定义视图，个人日期的固定规则由专门用例覆盖。
- 菜单多选保持展开，保存前先正常关闭选项面板；异步加载等待可见状态；连续新增失败检查后台队列与保留节点，不再等待旧只读输入框。
- 测试等待开关在 finally 中释放；引用浏览器测试自行启动隔离 Vite，不依赖固定本地端口。

## 验证结果

| 检查 | 最终结果 |
| --- | --- |
| 后端完整回归 | 814 / 814 通过；主测试库 PostgreSQL，迁移用例隔离 SQLite |
| 前端逻辑单测 | 392 / 392 通过 |
| 浏览器完整回归 | 68 / 68 份测试文件，105 项全部通过，0 跳过 |
| 接口探测 | 957 次，未捕获异常 0（修复前 48） |
| 前端构建 | 通过 |
| Django check、迁移一致性 | 无问题、无待生成迁移 |
| diff --check | 通过 |

本轮浏览器完整回归使用当前源码和模拟业务 API；生产没有进行写入验收。运行前后对 backend 和 frontend/src 共 320 个源码文件做整体 SHA-256 核对，结果一致，排除回归运行中源码变更：`c084af101b212ece5f63f90b01a7d17c6ed64d1f84e6f25356215c5968b13dcb`。

证据：`/tmp/task-system-fixes-20261108-6kJ9Uq/`。生产侧未执行写测试；后端测试为断网临时 PostgreSQL／SQLite，浏览器拦截业务 API。仍未进行真实钉钉客户端、真实中文输入法、多用户生产压力或真实网络故障的人工验收。

## 交付与发布边界

修复源码集中于本应用：
- 后端：`request_json.py`、`timeline_queries.py`、`task_views.py`、`views.py`、`text_mindmaps.py`、`task_label_conversion.py`、`daily_arrangements.py`、`management/commands/rollover_todo_timeline.py`。
- 前端业务代码：`components/TaskWorkspace.vue`，仅修正新建／删除视图成功后的切换时机。
- 回归：后端异常输入、顺延、迁移用例及浏览器夹具／等待／现行协议断言。
- 未更改 Auth、Portal、根 compose、网关或生产数据库。

持久化证据归档：`backups/apps/task-management/audits/task-system-fixes-20261108-6kJ9Uq.tar.gz`。主要包含 `backend-full.log`、`frontend-units.log`、`browser-full.log`、`browser-results.json`、逐文件浏览器日志、`endpoint-probes.json`、构建／系统检查日志及测试脚本。

发布前正式基线为前端 `text-mindmaps-tabs-20261108-v1`、API 后端 `text-mindmaps-sides-20261108-v1`，worker 为 `text-mindmaps-20261108-v1`。本次三个服务均已更新为 `audit-fixes-20261108-v1`；没有新增模型迁移。

## 正式发布记录

- 最终切换及验收：2026-11-08 09:50:36～09:52:14 UTC（上海时间 17:50:36～17:52:14）。发布目录：`backups/apps/task-management/audit-fixes-20261108-iWKCwF/`。
- 基于上一正式冻结输入，仅带入本轮后端修复、`TaskWorkspace.vue`、相关测试及文档；共享组件、Python 依赖约束和其他构建输入沿用正式版本。未带入其他窗口的共享组件改动或一次性收纳命令。具体输入差异、源码归档和校验见 `input-differences.txt`、`source-and-build-inputs.tar.gz`、`source.sha256`。
- 前端镜像：`mj_program/task-management-frontend:audit-fixes-20261108-v1`，ID `sha256:0b2e5ca4e03209e0d9270b2eee8f5f5ce40fc78c285a6b20725e9723182b1d8c`。
- API／worker 镜像：`mj_program/task-management-backend:audit-fixes-20261108-v1`，ID `sha256:bce65084d68dbbcbb44930cef3ff2429038497174a75d70f4be36e727cb48722`。
- 发布前数据库备份 `task-management.dump` 通过 `pg_restore --list` 与 SHA-256 校验；上传卷保持原挂载。没有新迁移、数据整理或生产测试写入。
- 冻结后端镜像在断网临时 PostgreSQL 中通过 49 项重点回归，包含异常输入、逐用户故障隔离、顺延续传及文本脑图保存；Django check 和模型迁移一致性检查通过。
- 候选和正式域名页面各 5 项浏览器流程全部通过：视图新建／删除／切换、每日安排、文本脑图，以及日期树和公司树的保存队列。业务 API 全部拦截为模拟数据。四视图用例增加 `TASK_BROWSER_BASE`，可直接验证冻结产物和正式页面。
- 首次正式页面验收发现文本脑图测试在点击“脑图2”后未等加载完成，立即读取仍是“脑图3”的标题并点击其删除叉，导致后续预期“脑图4”的编号断言超时。发布流程已回退旧版本；测试补充选中状态等待与标题断言后，候选和正式验收均通过，业务代码及发布镜像未改变。失败日志、备份和回退结果保存在 `attempt-1/`。发布脚本也限制回退仅由主进程执行，避免继承 ERR trap 的测试子 shell 重复回退。
- 正式 HTML 与相关 JS／CSS 返回 200，字节与冻结产物一致；HTML 禁止缓存，哈希资源长期缓存。live／ready 正常，未登录业务读写返回 401。API 与 worker 的修复源码哈希匹配冻结输入，三个服务健康，worker 心跳正常，发布日志无异常标记。
- 容器前后快照确认只替换了任务前端、API 和 worker；数据库、Auth、Portal、网关及其他平台容器的身份和启动时间均未变。临时候选页面服务与测试 PostgreSQL 已清理，统一预览未重启。

证据：`backend-release-tests.log`、`candidate-browser-recheck.log`、`published-browser.log`、`public-verification.log`、`running-verification.log`、`task-containers-after.txt`、`deployment-completed.txt`。发布状态补记仅更新工作区文档，不改已冻结镜像。

回滚使用同目录 `rollback.override.yaml`，仅将三个任务服务恢复到上述正式基线；无 schema 降级，无需恢复数据库。必要时从仓库根执行：

```bash
docker compose --project-name mj_program --project-directory /usr/local/mj_program_platform \
  --env-file server.env.docker \
  -f backups/apps/task-management/audit-fixes-20261108-iWKCwF/compose.base.yaml \
  -f backups/apps/task-management/audit-fixes-20261108-iWKCwF/compose.apps.yaml \
  -f backups/apps/task-management/audit-fixes-20261108-iWKCwF/rollback.override.yaml \
  up -d --no-deps --no-build task-management-backend task-management-timeline-worker task-management-frontend
```

执行回滚仍须持有平台发布锁并检查三个服务健康，保留发布后用户的业务写入，不用数据库备份覆盖正常数据。
