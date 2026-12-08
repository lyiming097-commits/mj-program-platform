# 暂时停用自动排程（2026-11-20）

2026-11-20 16:13:27（北京时间）自动排程停用及人工产能规则已配套正式发布，统一预览也已使用新后端。以下保留候选验收记录。见[正式发布记录](deployment-manual-20261120.md)。

当前为候选，**尚未正式发布**。仅修改生产排程 App，保留采购、平台、共享组件及工作树无关修改，不修改正式资源配置或写入测试任务。

## 实现

- APS 上下文增加自动排程能力字段；默认关闭。甘特宽屏工具栏、窄屏菜单、共享方案操作栏、任务列表及排程方案页均隐藏自动补排入口。旧后端缺少能力字段时同样默认关闭。
- 后端自动接口返回 `409 / APS_AUTO_SCHEDULING_DISABLED`。指定任务重排、旧成功操作重放及直接服务调用均受保护，保留鉴权优先和原有审计数据，不更改草案。
- 保留人工加入、日期编辑、拖动确认、校验及发布。产能未配置时不再强制确认人数、工时或日历；校验返回无法评估负荷的警告，需要人工判断计划可执行性。
- 未配置不等于零产能或停工：周历不渲染虚假的非工作日；日产能、负荷矩阵及排行说明无法评估；后端不据此产生超载。已确认的日历、零产能和真实超载继续生效。
- 缺工时及已知超载仍需审批权限和原因。非法日期、前后道、已开工、锁定、白名单、基线、版本冲突、事务锁及幂等规则保留。
- 算法和历史保留，服务配置 `APS_AUTO_SCHEDULING_ENABLED` 默认 `false`。本轮为临时停用；后续恢复须先补齐可靠资料并完成专项验收，无前端自助开启入口。无需数据库迁移。

## 验证

| 检查 | 结果 |
| --- | --- |
| 隔离 PostgreSQL 后端全套业务 | 104 项通过，包括 APS 并发发布及原办理 |
| 甘特浏览器专项 | 15 项通过，覆盖四车间、日期、拖动、版本、发布及停用入口 |
| 原页面及手机流程浏览器 | 10 项通过，含原排单、报工、附件和工艺入口 |
| 追加针对性检查 | 2 项通过，覆盖旧上下文及未配置产能的日／周矩阵和排行 |
| Django 系统检查 | 通过 |
| 迁移一致性 | 无变化 |
| App 独立性 | 291 文件通过，无跨 App 业务源码／数据库引用 |
| 正式配置隔离构建 | 显式使用 `server.env.docker`，1977 模块构建通过 |
| 统一预览 | 服务运行，匿名入口 401，保留登录及白名单 |

新增后端用例覆盖默认停用、显式任务重排、成功操作重放、未授权请求、无产能人工发布、保留已知超载／缺工时审批及已确认停工日历。原有自动算法测试显式启用测试策略，确保保留的逻辑仍有回归覆盖。

桌面实测 1440×900、1024×768：工具栏两行、单外框筛选、窄屏菜单及共享抽屉可用，无页面横向溢出。手机 390×844 原布局和办理未改动并通过回归。完整业务验证使用环回隔离 API 和独立 PostgreSQL，没有生产业务写入。

- [机器结果与构建摘要](evidence/manual-mode-20261120/verification.json)
- [后端测试](evidence/manual-mode-20261120/backend-tests.txt)
- [甘特测试](evidence/manual-mode-20261120/gantt-tests.txt)
- [原页面与手机回归](evidence/manual-mode-20261120/app-tests.txt)
- [追加日／周负荷检查](evidence/manual-mode-20261120/gantt-focused-tests.txt)
- [未配置产能周负荷](evidence/manual-mode-20261120/gantt-focused/manual-capacity-week.png)
- [1440 甘特](evidence/manual-mode-20261120/gantt/manual-gantt-1440.png)
- [1024 甘特](evidence/manual-mode-20261120/gantt/manual-gantt-1024.png)
- [产能未配置抽屉](evidence/manual-mode-20261120/gantt/manual-unconfigured-capacity.png)
- [390 手机办理](evidence/manual-mode-20261120/app-regression/mobile-task-390.png)

## 预览、发布及回退

[统一前端预览](https://oa.hzmaijie.com:4433/__preview/start?app=production-scheduling) 已读取当前工作区前端。预览仍连接正式 API，所以可以核对入口和显示变化；**正式后端更新前，自动接口拒绝策略及人工发布的新产能规则不会生效**。完整候选联调结果见隔离验证。当前正式版本仍是上一轮周历发布。

构建源码及产物在新盘 `backups/apps/production-scheduling/manual-mode-20261120/`，已核对 `/dev/sda` XFS 与规定 UUID。构建命令：

```sh
python3 scripts/frontend-release.py build --app production-scheduling \
  --env-file server.env.docker \
  --source-root backups/apps/production-scheduling/manual-mode-20261120/source-root \
  --out-dir /usr/local/mj_program_platform/backups/apps/production-scheduling/manual-mode-20261120/candidate-dist
```

没有安装候选镜像或重启正式服务。确认后再安排该 App 前后端及同源码 worker 的配套发布、新盘备份和健康验证。无迁移或数据回填，旧镜像可回退；已发布人工计划和审计保留，旧版本将重新执行原产能确认规则，不能据此重新开放自动操作。

## 尚未完成及技术债务

尚未完成的是预览确认后的正式发布。当前妥协是资料不足时由人员判断产能可行性，系统明确提示无法评估；不伪造资料或自动承诺可执行。该业务暂停及后续恢复要求记录为 `PS-MANUAL-001`（P2，待资料就绪）；既有 `PS-GANTT-001` 规模优化继续保留，无新增权限、精度或投递可靠性妥协。
