# 材料保障只读查询：候选交付与验证

2026-11-24。材料保障查询已获用户授权并正式发布，具体范围、99 项正式候选后端回归、38 项浏览器回归、备份及上线结果见[发布记录](deployment-material-availability-20261124.md)。下文保留原始完整候选的实现和验收记录；其中独立任务单接收迁移未包含在本次正式发布，生产环境未写入测试任务、库存或附件。

## 实现结果

- 生产任务单详情默认查看第一条明细，通过共享单外框选择控件切换，覆盖该明细全部实际耗料任务。执行配置前后，选择行的冻结身份保持稳定。
- 车间办理详情整合“材料保障”与原领料入口，保留确认、办理、仓储回执、生产工序及草稿保护；手机不挂载新材料表，也不请求新库存接口。
- 两处复用同一个 `MaterialAvailability.vue`。冻结需求来自详情正文；库存独立读取、重试、刷新，显示读取时间。材料、公司和数值有独立列宽，宽表只在表内滚动，库存数值不会被通用等宽列规则裁切。
- 全部公司库存逐公司显示，标记任务所属及停用范围。保障仅扣本执行任务和领料明细明确关联的有效剩余预留、真实已过账实领。公共库存、其他公司库存、采购在途、共享待分配预留均不扣减缺口。
- 未匹配、单位冲突、版本不符、关联未确认或历史身份有歧义时，显示“待核对”，不伪造零。共享预留只提示待分配，不重复保障各任务。
- 生产 → 采购 → 仓储走服务鉴权官方 API。用户不能指定任意物料和公司；不扩大服务调用方名单。查询不进入 `materials/read`、用料登记、预留写入或同步投递流程，不改变报工资格。
- PostgreSQL 一致性读取；采购在联网前后核对来源指纹，且在本地事务外联网。仓储批量读取实际身份与出库事实，处理多仓多批次、已确认历史签名及取消释放。每批最多 200 条目标，超出完整分块，返回各块观察时间与版本。

完整请求、字段和错误口径见[接口文档](api/material-availability-v1.md)。无模型变更，三个 App 的迁移一致性检查均为 `No changes detected`。

## 验证结果

| 检查 | 结果 | 证据 |
| --- | --- | --- |
| 生产排程 PostgreSQL：材料、来单、桥接、APS/办理规则 | 54 项通过 | [production-tests.log](evidence/material-availability-20261124/production-tests.log) |
| 采购 PostgreSQL：材料查询与现行来单 | 16 项通过 | [procurement-current-tests.log](evidence/material-availability-20261124/procurement-current-tests.log) |
| 仓储 PostgreSQL：材料、预留、实领、内部服务授权 | 29 项通过 | [warehouse-tests.log](evidence/material-availability-20261124/warehouse-tests.log) |
| 新材料表浏览器：两种桌面、失败/重试、明细切换、身份、手机 | 6 项通过 | [material-browser.log](evidence/material-availability-20261124/material-browser.log) |
| 既有八视图、手机六位报工及附件、草稿保护 | 10 项通过 | [app-browser.log](evidence/material-availability-20261124/app-browser.log) |
| 甘特周历、详情、拖动、方案及冲突 | 15 项通过 | [gantt-browser.log](evidence/material-availability-20261124/gantt-browser.log) |
| 任务列表与来单配置、表头筛选、分页、明细草稿 | 8 项通过 | [sheet-browser.log](evidence/material-availability-20261124/sheet-browser.log) |
| 前端日期及采购桥接单元检查 | 7 项通过 | [frontend-unit.log](evidence/material-availability-20261124/frontend-unit.log) |
| 正式配置隔离源码前端构建 | 通过，显式使用 `server.env.docker` | [frontend-build.log](evidence/material-availability-20261124/frontend-build.log) |
| 三个后端模型迁移一致性检查 | 均通过，无需新迁移 | 同目录 `*-migrations.log` |

以上为 **99 项相关后端回归、39 项浏览器回归、7 项前端单元检查**。不是三个 App 全量测试通过的声明。

扩展运行了采购 `test_workshop_material_readiness`，其中旧夹具 11 项失效（10 错误、1 失败）：仍调用已移除的采购车间下达入口，或预期采购旧报工为 409，而现行已停用接口返回 410。未为通过测试恢复旧办理能力；已复核记录在采购既有 `PM-TEST-003`。失败原始结果保存在 [procurement-tests.log](evidence/material-availability-20261124/procurement-tests.log)，不计入上表通过数。当前生产排程办理、桥接及数量校验另有上述通过的回归覆盖。

材料专项包含：全公司库存、零库存、部分预留和实领、共享待分配、取消释放、确认历史版本、多仓多批次、无仓储映射、未配置执行、单位冲突、六位数量、405 行完整分块、非法上游响应、来源撤回、401/403、慢响应与快速明细/身份切换。读取失败保留冻结需求，权限失败立即清空；手机附件和原办理继续可用。

PostgreSQL 专项验证 `REPEATABLE READ / READ ONLY`，另一个连接并发改变库存时，同次读取保持一致，下一次读取版本随真实库存变化。仓储 1／20 个目标的 SQL 次数相同；代码按批次准备关联，未逐材料或逐执行任务查库。

## 三服务隔离联调

使用本任务独立的 loopback PostgreSQL 容器，分别创建三个数据库；三个后端独立进程，不连接生产库。Auth 内部服务校验使用本地测试服务，材料读取链路使用真实 HTTP 官方接口；预留、领料及已过账出库由真实仓储业务方法生成。

[联调结果、请求耗时及 SQL 证据](evidence/material-availability-20261124/three-service-integration.json)：

1. 来单尚未配置执行任务：需求 `7.000001` 可见，任务预留/实领/缺口未知；只读请求没有创建执行关联。
2. 配置执行并完成关联：正式预留 `5.000001`、分批实领 `2.000001`，本任务剩余预留 `3.000000`，缺口为 `2.000000`。
3. 任务单与执行任务入口的数量一致。另一公司有 `123.000001` 可用库存，仍不改变任务缺口。
4. 仓储公共库存增加后，下次读取反映新库存，任务缺口保持 `2.000000`。
5. 三侧实际查询 SQL 均没有 `INSERT / UPDATE / DELETE`，自动断言成功。执行入口示例：生产侧 7 条、采购侧 16 条、仓储侧 12 条 SQL；包含来源/范围核对及事务控制，不是逐行增长。

耗时仅为小样本隔离联调观察，非正式负载基准。可复现工具为 `frontend/tests/material_availability.integration.py`，要求本任务隔离 PostgreSQL，且各 fixture 强制检查 loopback 地址及专用库名前缀；不得用于生产配置。隔离库使用 Docker 临时内存盘，本轮验证后已清理容器；测试证据保存在本报告目录，不是生产备份。重建测试库：

```bash
docker run -d --name material-availability-pg-20261124 \
  --tmpfs /var/lib/postgresql/data \
  -e POSTGRES_HOST_AUTH_METHOD=trust -e POSTGRES_USER=material_test \
  -e POSTGRES_DB=material_test -p 127.0.0.1:55447:5432 postgres:17.4-alpine3.21
.local/venvs/production-scheduling/bin/python \
  apps/production-scheduling/frontend/tests/material_availability.integration.py
```

## 截图

截图使用隔离任务及明确的测试库存响应，未展示生产业务数据。全部桌面检查页面无横向溢出；材料宽表可键盘聚焦、表内横向滚动。明细选择器沿用公有单外框，抽屉关闭归还焦点。

- 1440×900：[任务材料与公司库存](evidence/material-availability-20261124/task-material-1440.png)、[右侧实领与缺口](evidence/material-availability-20261124/task-material-values-1440.png)、[任务单明细切换](evidence/material-availability-20261124/sheet-material-1440.png)。
- 1024×768：[任务材料](evidence/material-availability-20261124/task-material-1024.png)、[右侧数量](evidence/material-availability-20261124/task-material-values-1024.png)。
- 390×844：[原手机详情及附件](evidence/material-availability-20261124/mobile-390.png)。
- 同目录 `app-regression/`、`gantt-regression/`、`sheet-regression/` 保存既有页面回归截图、请求和布局检查。

## 候选与预览

构建命令：

```bash
python3 scripts/frontend-release.py build --app production-scheduling \
  --env-file server.env.docker \
  --source-root .runtime/material-availability-20261124/source \
  --out-dir /usr/local/mj_program_platform/.runtime/material-availability-20261124/dist
```

仅复制前端源码与共享 UI 到隔离源码目录，不复制生产环境或 Secret；构建结果没有替换正式前端。

[生产排程统一前端预览](https://oa.hzmaijie.com:4433/__preview/start?app=production-scheduling) 使用当前前端源码，仍连接正式 API。预览入口服务正常，未登录检查返回预期的 401。**材料查询所需三个后端现已正式发布；本次未包含独立任务单接收迁移，该来单流程的预览限制仍在。完整任务数量场景以隔离联调结果为准。**不为预览增加后端路由或放开业务权限。

## 尚未完成、风险及回退

- 待用户确认后另行发布仓储、采购、生产排程三个后端及生产排程前端（P1，发布阶段待确认）。建议先仓储、再采购、再生产排程，随后执行新盘备份、健康与上线核验。
- 本轮没有新增业务实现技术债务或临时业务妥协；采购旧测试维护继续沿用 `PM-TEST-003`（P2），见前述记录。保留工作树其他修改，不改变现有手机、自动排程停用及办理规则。
- 新接口为只读增量扩展，无需迁移/回填/撤销生产事实。回退可先撤前端，再撤生产、采购、仓储新增读取入口；不删除旧单据、预留或实领事实。
- 库存为读取时点参考，不承诺未来占用；不同分块分别记录观察版本。任何办理仍在线执行原有实领、齐料、前道交接与版本校验，不将本表结果当成可报工授权。
