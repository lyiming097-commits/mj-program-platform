# 售前逻辑统一修正验证记录

**状态更新：本候选已于2026-11-20 11:35:33（上海时间）正式发布，迁移 `0037` 已生效。** 见[正式发布记录](../../logic-unification-release-2026-11-20.md)及[本次发布验证](../release-logic-2026-11-20/README.md)。下文是2026-11-19开发交付时的历史记录，其中“未发布／未接入”和镜像信息仅描述当时状态。

验证日期：2026-11-19。交付状态：**预览候选，未正式发布，未执行生产迁移**。正式项目等级及陈子耀个人自审例外保持原版。

## 环境与数据边界

- 后端使用 PostgreSQL 17.4 临时容器、独立测试数据库和临时数据目录，不连接生产数据库。
- 浏览器使用 Playwright 和模拟 API，生产 API 未用于测试写入，没有发送真实催办。
- 统一前端预览：<https://oa.hzmaijie.com:4433/__preview/start?app=after-sales-2>。本机预览服务已经读取本轮组件；入口保留身份鉴权，无身份访问返回401。
- 预览连接生产 API。生产尚未发布 `authoritativeStart`、`roleActionsV1` 和成果能力，相关位置显示“未接入”，不以旧归期或通用编辑权限代替。完整读写在隔离环境验证。
- 备份写入前及交付前均确认 `backups/` 底层为 `/dev/sda` 的 XFS，UUID `b6a8a116-d267-4755-b300-758729d7750b`。

## 结果

| 检查 | 结果与证据 |
| --- | --- |
| 后端主回归 | 183项通过；项目等级、个人自审、任务、CRM、查询、七岗面积。[日志](backend-main.log) |
| 后端增补 | 当前逻辑20项及项目查询35项通过，覆盖新增日期、成果、并发；其中4项为主回归后新增。[日志](backend-extra.log) |
| 最新后端逻辑复验 | 20项通过，包含空串面积缺失数、完整CSV合计。[日志](backend-latest.log) |
| 关联后端回归 | 138项通过；附件、轮次、售中交接、手机任务、权限、审批、合并和统计。[日志](backend-regression.log) |
| 独立后端用例总量 | 上述去重共325项，不把重复执行累加 |
| 模型与迁移 | `makemigrations --check --dry-run` 无遗漏；隔离数据库已执行新迁移。[日志](migration-check.log) |
| 前端逻辑测试 | 20项通过，含自动保存、分页、轮次、移动分享与统计空值。[日志](frontend-unit.log) |
| 项目管理与新逻辑浏览器 | 27项项目回归及10项新场景通过；Node输出39包含2个父测试。[日志](browser-final.log) |
| 交付截图复验 | 新逻辑10项再次通过，含成果登记、版本、打印和旧能力提示。[日志](browser-logic-final.log) |
| 其他浏览器兼容 | 费用/资料范围1项、任务中心看板1项、个人自审4项通过。见[前轮原始日志](browser-compatibility-raw.log)；其中旧项目管理失败已由上方最终27项通过结果替代 |
| 前端构建 | 隔离源码，显式指定 `server.env.docker` 的统一构建通过。仅有原有大chunk提示。[日志](frontend-build.log) |
| 构建配置 | 统一配置检查通过，企业ID和API配置没有省略或写死。[日志](frontend-config-check.log) |

浏览器曾遇到宿主网络变动引发的 `ERR_NETWORK_CHANGED`，仅初次导航资源完全未挂载时允许重新导航，不重复保存等业务操作。另修正模拟接口缺少节点筛选/报表分页字段，以及异步刷新测试未等待首次读取结束的问题；保留原业务断言。

公共遮罩检查中，本应用5处公共绑定通过；全仓命令因其他应用 `maijie-expense` 的两处既有问题失败，未修改其他应用，也不宣称全仓检查通过。

## 业务检查范围

| 范围 | 已验证事项 |
| --- | --- |
| 日期与面积 | CRM首次方案渗透、非CRM本地实际日期、缺失不使用创建时间、上海归日、查询/CSV与面积归期一致；面积零值、缺失、空串、去重及合计 |
| 节点任务 | 取消/软删排除、暂停计入、独立任务计数；真实节点筛选、未关联、全部任务、分页及URL恢复；任务完成不自动通过节点 |
| 任务角色 | 负责人开始/草稿/提交，发布者与两类管理员维护；管理员不能代提交/代审核、代理身份隔离、指定审核快照、陈子耀例外及其他人员互斥 |
| 紧急建议 | 上海跨日、逾期、明日、远期、无截止日；人工采用建议，日期/静默刷新不自动改值，普通保存保留历史值 |
| 成果 | 固定十类、稳定项、多附件、不可变版本、历史归类、任务/节点真实提交、待审隔离、打回/撤回重提、无需审核完成、晚审不覆盖新版、重开保留有效版 |
| 事务与权限 | 幂等重试、并发409、失败回滚、跨项目/非法来源拒绝、附件删除保护、私有下载及售中复用同一有效清单 |
| 页面状态 | 返回/前进后退、分组折叠、节点选择、未保存保护、目录失败、409保留输入、过期响应不覆盖新保存；原手机入口回归 |

## 截图

截图均为隔离模拟数据，不是生产业务记录。尺寸覆盖1920、1440、1024；80%、100%、125%通过**等效CSS视口宽度**模拟，未实际操作浏览器工具栏缩放。

- [项目流程1440](screenshots/project-1440-zoom-1.png)／[1024](screenshots/project-1024-zoom-1.png)：计数气泡、内部横向滚动、节点人员和任务筛选。
- [任务详情1440](screenshots/task-detail-1440.png)／[1024](screenshots/task-detail-1024.png)：完整应用外壳、成果/回复和能力按钮。
- [成果登记](screenshots/deliverable-register.png)／[待生效版本](screenshots/deliverable-version-pending.png)：新增或更新成果项、人工分类、附件及版本来源。
- [总面积及缺失数量](screenshots/area-total-1440.png)。
- [基本信息](screenshots/project-basic-read-1440.png)／[任务创建](screenshots/task-create-1440.png)。
- [390px原手机入口](screenshots/feedback-mobile-390.png)。
- 其余视口及缩放截图保存在本目录 `screenshots/`。

## 交付与运行状态

源码修改前备份及构建候选：

```text
backups/apps/after-sales-2/logic-unification-20261119-085437/
  source-before.tar.gz
  source/
  dist/
  changed-code-files.txt
  candidate-sha256.txt
```

构建命令：

```bash
/usr/bin/python3 scripts/frontend-release.py build --app after-sales-2 \
  --env-file server.env.docker \
  --source-root backups/apps/after-sales-2/logic-unification-20261119-085437/source \
  --out-dir backups/apps/after-sales-2/logic-unification-20261119-085437/dist
```

正式前端仍为 `sha256:ef6f9a02473b0a59e93d669629549f89c4905533e470284cc2861112fe674fe3`，后端仍为 `sha256:941430d9e51c7ff014ef4b29603cc4aaf1ff0a16181bd6d7e4e3c6746e80453f`。交付前两容器 running/healthy，公网 readiness 返回200。未更换正式镜像、未迁移生产数据库。

[业务说明与权限表](../../logic-unification-2026-11-19.md) · [可编辑逻辑图](../../diagrams/售前业务逻辑-2026-11-19.drawio) · [PNG](../../diagrams/售前业务逻辑-2026-11-19.png)。原JPG、已上线等级逻辑及个人自审规则文件与实施前备份一致。
