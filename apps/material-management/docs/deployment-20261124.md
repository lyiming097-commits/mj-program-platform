# 物料管理首次部署记录

完成时间：2026-11-24 13:49:39（北京时间）。用户明确要求“直接部署”，本次正式上线已完成的桌面设计版。

- 正式入口：<https://oa.hzmaijie.com:4433/material-management/>。
- 发布标识：`design-20261124-054744`；应用入口名称“物料管理”。
- 前端镜像：`sha256:17fe8f424829b12838c1ba0bfcffdcd6583304ff326318683993c3513bfd6f9c`。
- 后端镜像：`sha256:a0c4ab04caf2bdc3396f16b0110ba0c2affee56f7dbd07a77276c0aefa8f0180`。

## 业务边界

正式部署独立前端、脚手架后端和 PostgreSQL 服务。物料档案及标准 BOM 仍通过产品档案的 GET API 读取；新增与编辑只保存在页面内存，刷新后清空。未新增独立物料主数据维护、正式物料保存、导入或 BOM 编辑。继续使用现有平台登录和产品档案 BOM 权限，页面明确提示设计版与试填状态。

## 构建与接入

持有平台 App mutation lock，使用显式 `server.env.docker` 完成 `frontend-release.py check --app material-management` 以及 Docker Compose 构建。本机此前裸 build 产物没有用于上线。

从 manifest 生成候选配置，仅合入本 App 的服务、网络、卷、Secret 和所需平台注册。保留现有其他 App 运行配置。Auth 和网关固定使用各自原运行镜像，禁止依赖服务连带重建；Auth 仅同步内部服务注册，不执行迁移或历史清理。网关按标准流程重新创建以加载新路由。门户通过现有命令同步应用清单，容器没有重新创建。

首次尝试热加载网关后，公网新接口仍返回 404，自动回滚恢复原运行配置并保留已初始化的新数据库卷。第二次改为重新创建网关，正式地址与接口验证通过。首轮记录保留于 `backups/apps/material-management/design-release-20261124-054045/`。

## 备份与恢复资料

本次备份：`backups/apps/material-management/design-release-20261124-054744/`。已确认底层是 `/dev/sda` 对应 XFS，UUID 为 `b6a8a116-d267-4755-b300-758729d7750b`。

包含发布前运行配置、Auth/Portal 数据库归档（均经 `pg_restore --list` 校验）、原 Auth 镜像、上线镜像及网关镜像、App 与共享依赖源码、固定镜像的候选/回滚 Compose、部署脚本及日志、SHA-256 校验清单。私有 Compose 仅保存在备份目录，不进入 App 源码。新 App 为首次安装，没有既有业务数据；产品档案数据库没有修改。

恢复操作应重新取得平台 mutation lock，核对当前运行状态与备份，使用记录中的原镜像和运行配置。该记录只用于本次安装；后续其他应用发生变化后，不能直接覆盖全平台运行文件。容器回滚不自动倒退数据库；本次失败回滚保留新数据库卷，没有执行数据库恢复。

## 上线验证

- 新 App 三个服务、Auth、网关、门户、产品档案后端均 healthy；Auth/网关镜像与发布前一致。
- PostgreSQL 正式迁移完成：App 的 `0001` 至 `0004` 及 Django 依赖均已应用；`manage.py check`、`migrate --check` 通过。
- 正式首页、BOM、设置路径返回 200，公网 JS/CSS 与前端容器文件逐字节一致；没有加载 Vite 开发客户端。
- `/api/material-management/health/ready` 返回 200，数据库就绪。
- 未登录访问新 App 会话、权限、示例接口及产品档案 BOM 权限、物料列表均返回 401。
- 门户注册为 active，路径和名称正确；Auth 内部服务 `material-management-backend` 已启用。
- 浏览器测试直接使用正式 HTTPS 产物：7 个子场景、含父测试共 8 项全部通过，覆盖列表、分页、筛选、导出、详情、试填、返回保护、BOM、异常与权限、1440/1024/390 尺寸。API 全部模拟，断言没有业务写请求；未使用真实账号代操作生产资料。
- 全平台清单静态检查通过（24 个 App；该次检查跳过 Secret 文件，新增 Secret 在脚手架创建时已单独验证）。

结构化结果：[`verification/deployment-results.json`](verification/deployment-results.json)。详细线上浏览器截图、结果和日志保存在备份目录的 `evidence/`。

可复用浏览器命令（只替换 API，不修改真实数据）：

```bash
MATERIAL_MANAGEMENT_TEST_BASE_URL='https://oa.hzmaijie.com:4433' \
  node --test apps/material-management/frontend/tests/materials.browser.test.mjs
```

真实账号下的业务数据展示仍依赖账号现有 BOM 权限；本次没有进行真实账号登录后的人工验收。源码未提交 Git，其他任务的工作树修改保持不变。
