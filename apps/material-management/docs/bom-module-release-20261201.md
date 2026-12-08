# BOM 独立系统正式发布 · 2026-12-01

已按用户“部署”指令完成正式发布。新入口：<https://oa.hzmaijie.com:4433/material-management/>。

- 产品档案的 BOM 管理入口及 BOM 设置在接管后隐藏；原产品主档保留，产品相关 BOM 从新系统读取。旧 BOM API 将调用者身份转发到新系统，旧表保留用于审计，不再接收 BOM 业务写入。
- 新数据保存在物料管理自己的 PostgreSQL。最终迁入产品引用 1,086、物料 31,716、BOM 64、节点 7,719、分组 1、权限配置 1、历史 233；组合及组合明细均为 0。
- 旧系统写入冻结时间：`2026-12-01T07:22:31.587788+00:00`。最终快照 SHA-256：`fdd8f4a02e06a06d9ecac90345af9d9b14b4b1b6346d142ab6999cdb444ee775`。导入预检、导入后逐字段校验、激活前复核全部通过，源管理权状态为 3，目标写入状态为 active。
- 采购、仓库、生产排程的物料同步进程在切换前暂停、切换后重启。原内部读取接口继续使用原物料编号。

## 发布边界与验证

产品档案基于线上 `material-feed-403-20261130-073105` 后端和 `price-ignore-20261130-072445` 前端源码，仅加入 BOM 分离改动；未发布工作树中独立产品域等无关改造。当前源系统不依赖未发布的 domains 模块。发布包在独立 PostgreSQL 上运行 99 项源后端相关测试、94 项目标镜像后端测试，全部通过。两套前端使用显式 `server.env.docker` 和 `--source-root` 通过生产配置校验及构建。

上线前发现物料管理内部主机名未列入 ALLOWED_HOSTS，已补充 `MATERIAL_MANAGEMENT_INTERNAL_ALLOWED_HOSTS`（默认仅 `material-management-backend`），修复已进入最终目标镜像；未放宽用户权限或服务认证。

上线检查包括：四个服务健康、源/目标管理权及快照摘要、三个真实消费者的内部认证和跨页读取、产品 BOM 内部只读结构、公网 HTML 和资源文件与候选产物逐字节比较、未登录业务接口返回 401。此前页面自动化覆盖 1440/1024/390 三种宽度。没有使用真实账号提交业务写操作，也没有声称完成真实设备登录验收。

## 备份与运行记录

完整发布目录：`/usr/local/mj_program_platform/backups/apps/material-management/bom-release-20261201-071455`，实际存储在 `/data/disk1/backups/mj_program_platform/apps/material-management/bom-release-20261201-071455`。

发布前确认 XFS UUID `b6a8a116-d267-4755-b300-758729d7750b`。目录内保存两端数据库备份、最终冻结时的数据库备份、旧镜像归档、旧容器与运行配置、隔离源码和指纹、最终迁移快照、发布描述及各步骤日志。私有环境配置与业务快照不复制到源码文档。

最终镜像：

- `product-archive-backend`：`mj_program/product-archive-backend:bom-split-20261201-071455`
- `product-archive-frontend`：`mj_program/product-archive-frontend:bom-split-20261201-071455`
- `material-management-backend`：`mj_program/material-management-backend:bom-split-20261201-071455-hostfix`
- `material-management-frontend`：`mj_program/material-management-frontend:bom-split-20261201-071455`

目标已开放写入后，禁止直接回退旧库或将旧 BOM 管理权改回 1；后续故障须基于新库保留已产生的数据处理。旧镜像备份不等于可以无条件切回旧数据库。
