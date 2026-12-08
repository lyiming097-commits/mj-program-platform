# 历史前端验收记录

> 本文仅记录已退役的早期本地预览实现及其历史验收结果。采购 App 当前固定使用后端工作区，不再提供本地预览运行模式；逐项页面、字段和前置条件以 [原型对齐清单](prototype-alignment.md) 为准。

日期：2026-10-22。范围仅 `apps/procurement-management/`，未部署。

## 实现范围

- 首页默认进度视图，四种视图与五个二级工作区使用同一预览状态。任务、产品、库存、采购、来源需求及 BOM 单据相互关联。
- 从 V2.3 原型整理代表性任务、产品级进度快照、66 个进度字段、20 个预设视图配置及 BOM 明细；采购任务主链路按原型脚本迁移为 Vue/domain 实现，不加载 iframe。
- 新增内部/备库/采购需求、退回修改与重新审批、逐产品负责人分配、任务接收、BOM 分流和草稿去重、采购合同审批/下单、预计到货/延期/跟进、退货撤销及处理、库存参数和备库申请均为本地预览操作。
- 进度业务字段只读，提供字段显隐、顺序、宽度、冻结、条件、分组、排序、选择、CSV 及独立视图管理。后续装配、检验、仓库及财务节点只展示状态。
- 详情复用 `PlatformDetailDrawer`；表单、表格、工作区、预览计算、命令与数据存储分离；`App.vue` 保留平台外壳、真实会话与导航保护。
- 早期版本曾使用无业务数据的正常入口和 `preview=1` 预览门槛；当前版本已移除该门槛，旧参数只做同页清理。sessionStorage 仍按真实登录会话、用户及代理身份隔离，刷新保留；角色和账套只影响模拟操作。

## 已验证

| 检查 | 结果 |
| --- | --- |
| `npm ci` 与 `npm run build` | 通过 |
| `npm test` | 14 项领域及存储单元测试通过 |
| `npm run test:browser` | 6 组浏览器场景通过 |
| Django `manage.py check` | 通过 |
| Django `manage.py test` | 12 项通过；独立 SQLite 内存测试数据库，临时允许测试用例中的 Host |
| `appctl.py check --skip-secrets` | 21 个 App manifest 验证通过；按命令要求跳过 Secret 文件 |
| 遮罩检查限定采购 App 及共享 UI | 通过；采购 4 处、共享 UI 8 处公共绑定 |
| 共享遮罩浏览器基准 | 9 项通过；测试进程复用采购 App 的 Playwright 与系统 Chromium |
| `git diff --check -- apps/procurement-management` | 通过 |
| 实际 18081 开发入口 | 真实开发登录、直达、刷新、前进后退通过，连续观察 31 秒无重载、无认证失败、无页面错误 |

浏览器场景包括：四种首页视图及全部二级路径、视图新建/重命名/删除、字段/列宽/冻结/筛选/分组/排序/勾选/CSV、完整新增到采购跟进链路、退回来源修改后重新审批、退货撤销、备库和库存参数、模拟角色/账套限制、无结果、字段错误、键盘选择与 Escape、浮层边界、焦点归还、完整遮罩点击与跨界拖动、关闭/历史/刷新/退出登录/退出代理/侧栏的草稿保护。

检查 1440×900、1024×768、390×844，页面和业务工作区无横向溢出，宽表在表格容器内滚动。测试截图：`/tmp/procurement-1440x900.png`、`/tmp/procurement-1024x768.png`、`/tmp/procurement-390x844.png`、`/tmp/procurement-live-18081.png`。

## 既有检查边界

完整运行 `node scripts/check-backdrop-dismiss.cjs` 时，仍报告 `apps/task-management/frontend/src/components/MindMapNode.vue:1332` 的既有直接遮罩关闭绑定。采购 App 未报告违规；沿用同一检查器限定采购 App 和共享 UI 扫描后通过。本轮未改动该任务系统文件，也未改动仓储等其他 App。

直接在运行容器中执行后端测试时，独立 exec 进程未带启动脚本注入的数据库密码，无法创建 PostgreSQL 测试库；因此使用仅作用于测试进程的 `DB_ENGINE=sqlite`、`SQLITE_NAME=:memory:` 和测试 Host 白名单执行现有 12 项测试。没有改变运行服务的配置或数据库。

## 复现入口

正常地址：`http://127.0.0.1:18081/procurement-management/`。

当前地址：`http://127.0.0.1:18081/procurement-management/`。

在 App 的 `frontend/` 下执行 `npm test`、`npm run test:browser`。本地开发容器已启动时，可执行 `npm run test:live` 验证真实会话和 31 秒稳定性。真实采购 API、上传、岗位授权和跨 App 集成不在本次验收范围。
