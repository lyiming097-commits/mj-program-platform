# 深查修复正式发布

用户明确要求部署后，2026-11-27 18:10（北京时间）完成任务前端、API与跨日worker切换，版本为 `task-regression-20261127-v1`。正式卡片、资源及真实PostgreSQL只读接口复验通过。

## 生效范围

- 进度登记窗口不再将中文输入法的Esc当作关闭，也不会抢占上层模态窗口的Esc／Tab。正常关闭、Tab循环、草稿和提交中保护保持。
- 部门当天提醒在任务完成／终止后，继续按首次触发快照返回登记必填要求，与提交校验一致：十天倍数仍必填，其他日期仍可空；登记不改变任务阶段。

从正式前端 `task-palette-20261127-v1` 和后端 `task-process-20261127-v1` 的冻结源码准备隔离候选，仅合入 `TaskReminderResponseDialog.vue`、`department_work.py` 两个运行文件及五个回归测试文件。现有2px向内描边、阶段配色、完成／终止按钮、正式工作台及共享代码均沿用正式基线。没有数据库迁移、历史初始化或生产测试业务写入。

## 验证

- 完整深查已运行632项前端单测、1612项后端检查，SQLite跳过的32项另在PostgreSQL补测通过；18个浏览器文件76项测试计数通过，详见 [全量回归记录](task-regression-audit-2026-11-27.md)。
- 本次冻结候选再次运行632项前端单测；118项相关后端检查中115项通过、3项并发用例在SQLite跳过，其PostgreSQL场景已由前轮覆盖。输入法、上层模态及登记草稿浏览器回归通过。
- 候选和正式编译页面各19项卡片检查通过，包含批准的配色与向内描边、悬停、日期与负责人编辑、登记、领导意见、草稿及冲突处理；业务API均模拟或阻断。
- 候选和正式各33项真实PostgreSQL只读检查通过，包含179个任务／人员登记授权组合；强制只读事务且回滚，未进行真实接收、审批或登记提交。
- 生产配置预检及显式 `server.env.docker` 的隔离构建通过；正式入口和55个静态资源哈希匹配，旧入口内容仍可访问，受保护接口拒绝匿名访问。统一预览返回200。
- 三个任务服务均健康、重启次数0，数据库健康，目标挂载保持；155个非目标容器ID与启动时间保持。启动日志未检出错误／警告标记。

生产检查未代替真实用户登录或真实业务提交；写入行为使用隔离后端测试和模拟浏览器验证。本轮未重复执行全部PostgreSQL并发用例，不将SQLite跳过计为通过。

## 备份与回退

发布目录：`backups/apps/task-management/task-regression-release-20261127-82uZ4U/`。创建与切换前均确认其底层为 `/dev/sda` 的XFS，UUID `b6a8a116-d267-4755-b300-758729d7750b`。

目录保留冻结源码、旧前后端镜像、私有容器及Compose配置、最终一致性数据库和附件备份、SHA256及校验清单。最终备份期间仅短暂停止任务API和worker，之后只更新三个任务服务。两个临时候选容器在验收后移除，`:server`标签更新至新版。

代码回退须持有 `.runtime/platform-app-mutation.lock`，使用本目录 `compose.base.yaml`、`compose.apps.yaml`、`previous.override.yaml`，显式指定平台根目录及 `server.env.docker`，仅对任务三个服务执行 `up -d --no-deps --no-build --wait`。前端恢复 `task-palette-20261127-v1`，后端及worker恢复 `task-process-20261127-v1`，并同步恢复相应`:server`标签。没有表结构变化，常规代码回退不要恢复数据库或覆盖上线后的业务记录。

主要证据：`evidence/release-complete.json`、`cutover.json`、`frozen-tests.json`、`frozen-reminder.tap`、`candidate-verified.json`、`production-verified.json`、`candidate-api.json`、`production-api.json`、`production-assets.json`；备份清单为 `initial-backup.sha256`、`data-backup.sha256`。后续修改继续先预览，明确要求后发布。
