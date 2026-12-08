# 车间排单六阶段验收记录

日期：2026-10-26。范围：`apps/procurement-management/`。基准为 V2.3 原型最终运行行为及 [开发计划](workshop-development-plan.md)。本轮不部署，不改仓储、Auth、门户及网关代码。

## 交付

| 阶段 | 已实现结果 | 主要位置 |
| --- | --- | --- |
| 1 模型与契约 | 保留既有生产来源单及主键，新增 14 张执行/装配表；本地与外部进度分属不同 authority；账套关联约束、不可变历史、岗位及版本检查 | `backend/procurement_management_api/workshops/`、`assembly/`、迁移 `0006–0007` |
| 2 真实看板 | 钣金、木工、装配；订单/产品树、日期/顺序视图、分类筛选、分页、共享详情抽屉、图纸下载、个人默认视图 | `frontend/src/workspaces/WorkshopSchedulingWorkspace.vue` |
| 3 排单与资源 | 下达、多个资源预约、产能与续作计算、锁定/释放、排序、整单排产判断、故障顺延/释放及恢复提前 | `workshops/task_services.py`、`scheduling.py`、`faults.py`、`schedule_projection.py` |
| 4 生产执行 | 工序轴、分批与整数报工、前道交付限制、完成比例、人工交接、钣金返工及保留历史 | `workshops/execution.py` |
| 5 装配 | 来源产品与拆分行、草稿编辑/预览/打印/下发、收件区、小组排单、齐料、计时/计件及服务端金额计算 | `assembly/`、`frontend/src/components/workshops/` |
| 6 联动 | 采购详情及进度读取车间事实；多车间产出取最小值；本地仓库请求、有效回执关联、历史快照失效和原型补充导入 | `workshops/progress.py`、`warehouse.py`、`prototype_seed/workshops.py` |

接口、权限、字段及事务规则见 [车间 API](workshop-api.md) 与 [输入字段](backend-api-inputs.json)。物理模型见 [已实现 DBML](procurement-tasks-implemented.dbml)，当前为 93 张表；[完整逻辑 DBML](procurement-management.dbml) 已同步车间和装配来源关系。

## 数据与开发环境

本地开发数据库已应用 `0006` 和 `0007`，既有来源单及历史数据保持。`seed_procurement_workshops` 先预览回滚，再显式 `--apply`：新增 18 个车间、48 道配置工序、54 个资源、77 个装配来源，并关联最终看板的 10 条只读历史事实。基础 62 张原型任务及 142 条产品未重建。

原型没有提供固定设备吞吐量，导入的资源保持停用，管理员核对实际产能后启用。原型缺少的预约、报工、交接记录保留未知，不生成虚假执行过程。真正的新任务通过 BOM 生产草稿或装配任务单下达，全部操作写入后端。

开发入口：`http://127.0.0.1:18081/procurement-management/workshop-scheduling/`。打开页面只查询；配置初始化、默认视图保存和样例导入均为显式操作。测试办理数据只在隔离测试库内创建。

## 验证

下表记录实际执行结果，包含组合运行的超时与单独复跑，避免将局部结果写成全量通过。

| 检查 | 结果 |
| --- | --- |
| PostgreSQL 全采购测试 | 完整 119 项全部通过，隔离测试数据库正常清理 |
| 新车间专项用例 | 10 项通过，含跨页排序、仅备库来源及整单部分排产；追加 PostgreSQL 10 项专项验证通过，含计划日期与产能计算 |
| 真实前后端集成 | 完整 16 项通过；车间最终改动后 5 项专项再次全部通过，覆盖实际列表/抽屉滚轮及默认视图 |
| 原型对照浏览器回归 | 最终完整运行 39 项全部通过；早期 2 项超时在单独及最终完整复跑均通过，未据此改写业务实现 |
| Django 检查 / 迁移漂移 | `check` 无问题；`makemigrations --check --dry-run` 无变更 |
| 平台清单检查 | 21 个 App 通过，按命令跳过 Secret 检查 |
| 遮罩静态检查 | 采购 App 4 处公共遮罩绑定无违规；全仓检查因范围外 `apps/task-management/frontend/src/components/MindMapNode.vue:1332` 的既有遮罩关闭方式失败，未修改该 App |
| 前端单元 / 构建 | 98 项全部通过；Vite 构建成功，保留既有大包体提示 |
| 18081 开发容器只读浏览器验收 | 通过：10 条只读原型事实、三车间、直达/刷新/前进后退、四种尺寸与 31 秒无循环重载；无业务写入 |

浏览器覆盖了直达、刷新、前进/后退、409 表单保留、未保存取消/放弃、列表及详情正文真实滚轮、固定操作栏可达、装配草稿/打印/下发、齐料前置及计件金额。桌面尺寸为 1440×900、1024×768、1280×600；390×844 检查原有手机入口，桌面新功能不替换手机流程。

界面证据：[1440×900](evidence/workshops/board-1440x900.png)、[1024×768](evidence/workshops/board-1024x768.png)、[较矮窗口](evidence/workshops/board-1280x600.png)。这些截图来自隔离真实 API 场景；[18081 开发容器](evidence/workshops/live-18081.png) 使用实际原型导入记录。

复现命令（仓库根目录）：

```bash
npm --prefix apps/procurement-management/frontend test
npm --prefix apps/procurement-management/frontend run build
npm --prefix apps/procurement-management/frontend run test:browser
PROCUREMENT_TEST_PYTHON="$PWD/.local/venvs/procurement-management/bin/python" npm --prefix apps/procurement-management/frontend run test:integration
DB_ENGINE=sqlite SQLITE_NAME=:memory: .local/venvs/procurement-management/bin/python apps/procurement-management/backend/manage.py check
DB_ENGINE=sqlite SQLITE_NAME=:memory: .local/venvs/procurement-management/bin/python apps/procurement-management/backend/manage.py makemigrations --check --dry-run
python3 scripts/appctl.py check --skip-secrets
node scripts/check-backdrop-dismiss.cjs
node apps/procurement-management/frontend/tests/workshop-live.mjs
```

PostgreSQL 专属验收使用本地采购开发容器内 Django 的隔离 `test_` 数据库，执行 `python manage.py test procurement_management_api --noinput`。覆盖并发锁定、并发额度下发、重复报工幂等、故障批次回滚、跨账套关联拒绝、不可变记录及 `0005 → 0007` 升级保留；SQLite 不能代替这些结论。

## 外部接口边界

仓库协同交付的是本 App 持久化请求及已导入有效仓库回执的关联处理。自动发送尚待正式跨 App API；页面明确显示待发送/待回传。生产完工、人工交接与合格入库独立记录。回执过期后恢复待回传并要求关联当前版本；合格量不会由车间按钮自行增加。

装配成品协同请求保存为 `finished_receipt`，正式成品入库回执契约待联调；不使用成品出库回执代替。实际工资发放、库存记账和跨 App 自动收发不在本轮边界内。
