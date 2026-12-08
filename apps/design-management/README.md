# 定制设计管理系统

App ID：`design-management`。桌面优先，用于商务订单中定制产品的图纸设计与交付。第一版仅交付图纸，不生成或回传 BOM，不替代产品档案或产品开发系统。

## 使用流程

1. 商务保存订单中的定制产品后，点击“下发设计”。每个订单产品行对应一条设计任务，数量只作参考。
2. 设计负责人在“设计任务”里查看订单分组，分配设计人员、设置计划交付日期。
3. 设计人员接单开始，保存进度和待交付图纸，填写交付说明，点击“交付图纸”生成 V1、V2 等不可覆盖的版本。
4. 图纸交付后手动“完成确认”。只有已完成任务可“重启任务”；重启保留历史，当前轮次需重新交付后才能完成。
5. 商务改了来源要求并再次下发时，设计任务显示待确认变更。设计负责人核对新旧内容后确认；既有设计记录和版本不被覆盖。

商务阶段与设计任务独立完成、独立重启，设计 App 不调用商务阶段完成接口。已下发的产品后来取消定制或从订单移除，不会自动删除设计任务，避免丢失设计工作；此版本不含撤销/作废联动。

## 权限

- 管理员：全部设计业务及权限配置；平台系统管理员可初始化权限。
- 设计负责人：全部设计任务，分配设计人员、计划日期、确认来源变更和图纸交付。
- 设计人员：仅访问分配给自己的任务，记录进度、上传交付图纸、完成与重启自己的任务。

人员选择仅包含平台在职、账号启用且具有“设计人员”权限的员工，支持姓名、工号、平台拼音字段搜索。权限使用模板的部门/含下级/人员/排除规则，角色可叠加；代理操作按当前有效身份授权，审计同时保存有效用户与代理操作者。

## 存储与接口

独立 PostgreSQL 数据库及私有图纸卷 `design_management_drawings`。图纸下载逐条检查任务权限，采用随机存储名，强制附件下载，不公开挂载媒体目录。单文件最大 49 MiB，兼容平台网关的 50 MiB 请求上限；允许 PDF、DWG、DXF、STEP/STP、IGS/IGES、SolidWorks、PNG/JPG 和 ZIP。

所有写入检查任务 revision 并锁定任务行。来源订单行建立唯一约束，重复下发幂等；交付版本和原始来源快照保留；源码内不含测试业务存储、凭据或业务假数据。

详细接口：[图纸交付接口](docs/api.md)。

缺陷修复与验证记录：[2026-12-01 检查结果](docs/bugfix-2026-12-01.md)。

## 当前交付状态

- App 代码、迁移、权限、列表、详情、图纸上传下载、版本交付、独立完成/重启已实现。
- 2026-12-01 已正式部署，并接通商务订单“设计定制”中的“下发设计 / 打开设计系统”。正式入口：`/design-management/`；统一预览已登记该应用，沿用真实 API 和平台权限。
- 独立数据库、私有图纸卷、服务凭据、网关及门户入口已安装。未用真实员工账号写入生产测试业务，也未自动授予普通员工设计权限；初次使用由平台系统管理员在“设置”中分配角色。
- [接线补丁](docs/platform-integration.patch) 仅保留为历史参考：商务部分已安装并补充响应与异步状态校验；预览脚本部分不再需要，应用由 manifest 自动发现。不要重复应用该补丁。
- 生产配置保留环境声明的允许域名，并追加内部服务名 `design-management-backend`，使商务可经服务鉴权调用设计 API。
- 浏览器测试使用隔离接口与测试数据，仅用于验收；截图不是生产业务数据。

详见 [首次发布记录](docs/release-2026-12-01.md)。

## 验证

从仓库根目录执行（务必显式指定测试模块，避免根目录发现其他平台测试）：

```bash
.local/venvs/design-management/bin/python apps/design-management/backend/manage.py test design_management_api --noinput
.local/venvs/design-management/bin/python apps/design-management/backend/manage.py makemigrations --check --dry-run
npm --prefix apps/design-management/frontend ci
npm --prefix apps/design-management/frontend run build
node --test apps/design-management/frontend/tests/workspace.browser.test.mjs
python3 scripts/appctl.py check --skip-secrets
```

浏览器测试复用工作区 `.codex-artifacts` 中的 Playwright；可通过 `CHROMIUM_PATH` 指定浏览器。只允许本地 Vite 和已模拟的接口请求，其他请求被拦截。

PostgreSQL 并发用临时容器和内存卷验证，不能将 SQLite 的通过结果当成数据库锁验收。正式构建、迁移及上线按平台发布规范，生产前端必须显式使用 `server.env.docker`，不直接部署此处的本地验证产物。正式部署前确认新盘备份挂载，备份统一写入 `backups/`。用户确认预览后才执行正式发布。
