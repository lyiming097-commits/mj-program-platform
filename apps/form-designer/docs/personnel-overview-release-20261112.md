# 人员排查左右两列正式发布（2026-11-12）

用户明确要求“部署”后，于北京时间 15:02 完成正式切换。正式入口：<https://oa.hzmaijie.com:4433/__preview/exit>，刷新后进入“审批中心 → 设置 → 人员排查”。

左侧按关联审批流程数降序列出参与人员，默认选中第一人；右侧每个审批一行，保留原展开内容、流程图与人员替换。统计、搜索、请求状态与手机范围见 [功能说明](personnel-overview-preview-20261112.md)。

## 发布范围

以当前线上 `approval-performance-20261112-064535/source` 为基底，仅叠加 `WorkflowPersonnel.vue`、`workflow-personnel.ts`、`ApprovalWorkspace.vue` 三个业务文件。冻结源码、逐文件哈希及范围补丁均保留；测试使用已审核的人员排查和权限回归用例。仅切换审批前端，其他平台容器 ID 与镜像核对一致。审批后端继续使用已发布性能优化镜像，无迁移或业务数据变更。

正式镜像：`mj_program/form-designer-frontend:personnel-overview-20261112-070010`，SHA256 为 `91aec288d1717ea378629a452bba6bffd39fe79c3afdd38b4fa6964509122eb2`；对应 `server` 标签已更新。入口脚本为 `/form-designer/assets/index-C101W3L_.js`，前一版本哈希资源继续可用。

## 新盘备份与回退

发布资料统一存于 `backups/apps/form-designer/personnel-overview-20261112-070010/`，实际位于 `/data/disk1/backups/mj_program_platform/apps/form-designer/personnel-overview-20261112-070010/`。写入及发布前验证底层设备 `/dev/sda`、XFS、UUID `b6a8a116-d267-4755-b300-758729d7750b`。

- `previous/approval-before.dump`：110,748 字节，SHA256 `99d4e642695c358561ead93de7da2e6a7fad957249b8dc6d1fff1bb088a1f963`，经 `pg_restore --list` 验证；包括本 App 数据库中保存的图片和附件。
- `previous/frontend-image.tar.gz`：24,878,387 字节，SHA256 `e206c512d54bd17859aea853d342328c5de901095f42f756ea61cb6ed3e0a6fd`，经 gzip 完整性检查。旧镜像另有 `before-personnel-overview-20261112-070010` 标签。
- `previous/source/` 保存发布前冻结源码，`previous/` 还保存运行配置；回退 Compose 为 `rollback.private.json`。私有备份及配置不进入源码交付。

回退命令：

```bash
python3 backups/apps/form-designer/personnel-overview-20261112-070010/release.py --rollback
```

脚本取得平台变更锁并拒绝覆盖后续前端版本，仅恢复前一审批前端镜像及 `server` 标签，重新验证健康并重载网关。普通前端回退不恢复数据库，避免覆盖后续业务操作。

## 验证

- 冻结前端 TypeScript、Vite 构建通过；发布前正式构建 14 项浏览器检查通过。
- 切换后公网入口与 4 个静态资源逐字节匹配，前一版本资源可用；审批前端、后端、PostgreSQL 和网关均健康，网关和审批就绪接口返回 200。
- 人员排查、分类配置、人员目录及权限接口匿名访问仍返回 401；旧审批路径返回 410。
- 从正式网址读取真实静态资源，再通过 14 项相关浏览器检查，覆盖排序去重、默认首人、逐行布局、2048/1440/1024px 桌面及 390px 手机、键盘和拼音搜索、快速切换与过期响应、失败重试、空状态、替换候选与计数、409 及离开保护、既有权限页。
- 浏览器业务接口使用隔离模拟数据，没有写入生产审批或权限；未进行真实账号业务写入或钉钉原生客户端检查。

证据：发布目录中的 `build.log`、`browser.log`、`public-browser.log`、`artifacts/`、`public-artifacts/`、`prepared.json`、`result.json`、`containers-before.json`、`containers-after.json`。成功标记为 `apply.log` 中的 `PERSONNEL_OVERVIEW_PUBLISHED`。
