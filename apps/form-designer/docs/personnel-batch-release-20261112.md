# 人员排查表格、抽屉与批量替换正式发布（2026-11-12）

用户确认“部署吧”后，于北京时间 16:30 完成正式发布。正式入口：<https://oa.hzmaijie.com:4433/__preview/exit>，进入“审批中心 → 设置 → 人员排查”。

本次上线已验收的紧凑人员列表、流程搜索筛选表格及二级流程抽屉。抽屉顶部固定显示已选节点数和模板人员搜索选择框，仅当前人员相关节点可选，再次点击取消；通过“确定替换”批量提交，支持部分失败后继续处理剩余节点。细节、搜索契约及顺序提交边界见 [功能与预览验证记录](personnel-compact-preview-20261112.md)。手机保持原界面与单节点操作。

## 发布范围与版本

基于此前正式发布的 `personnel-overview-20261112-070010/source` 冻结源码，只叠加 `WorkflowPersonnel.vue`、`PersonnelFlowNodes.vue`、`platform.d.ts` 三个源文件，以及对应浏览器用例。共享 UI 与线上基底一致。正式构建产物与本轮预览验证产物逐字节一致。

正式镜像为 `mj_program/form-designer-frontend:personnel-batch-20261112-082756`，镜像 ID 为 `sha256:6a96aecf3edf1efe27f908a457fdc14d8149e6651ac8b23ead5273cab82e0b05`，`server` 标签已同步。主资源为 `index-DpsccfOK.js` 和 `index-CDYzyWMi.css`，保留之前的哈希资源供已打开页面继续读取。

本次只切换审批前端，审批后端仍为已发布性能优化镜像；没有迁移或生产业务数据写入。切换前后核对其他平台容器 ID 和镜像一致。

## 新盘备份与回退

发布资料位于 `backups/apps/form-designer/personnel-batch-20261112-082756/`，实际存储于 `/data/disk1/backups/mj_program_platform/apps/form-designer/personnel-batch-20261112-082756/`。备份与发布前已确认 `/dev/sda`、XFS、UUID `b6a8a116-d267-4755-b300-758729d7750b`。

- `previous/approval-before.dump`：110,906 字节，SHA-256 `210a87c178ce6e8050257580bbc32b64e1485fcb47b5b7d3cc57b92daf6cdc65`，经 `pg_restore --list` 验证；包含本 App 数据库保存的附件。
- `previous/frontend-image.tar.gz`：25,155,775 字节，SHA-256 `9bad2fe88d31fe6d81929d880293007b3c17d8945a31f988e8d887ff74d54a5b`，gzip 完整性检查通过。
- `previous/source/`、运行配置副本及 `rollback.private.json` 保留发布前源码和回退配置；`source/`、`source-manifest.json`、`approved.patch` 记录本次发布范围。

需要回退本次前端时执行：

```bash
python3 backups/apps/form-designer/personnel-batch-20261112-082756/release.py --rollback
```

脚本使用平台变更锁，拒绝覆盖后续发布，恢复上一审批前端及 `server` 标签并验证健康。普通前端回退不恢复数据库，避免覆盖发布后的业务数据。

## 验证证据

- 冻结源码 TypeScript、Vite 构建通过；发布前 10 项人员排查浏览器检查通过。
- 正式入口及 4 个静态资源逐字节匹配，旧资源仍可访问；前端、后端、数据库和网关健康，就绪接口返回 200。
- 人员排查、分类、目录、权限接口匿名请求仍为 401，旧审批路径为 410。
- 正式网址加载实际发布资源后，10 项人员排查浏览器检查全部通过，覆盖桌面 2048/1440/1024px、390px 手机、流程筛选、模板人员搜索、节点多选与取消、未保存保护、保存冲突及批量部分失败重试。
- 浏览器业务接口使用隔离模拟数据，没有向生产审批或权限写入测试数据。未执行真实账号替换或钉钉原生客户端测试。

证据保存在发布目录的 `build.log`、`browser.log`、`public-browser.log`、`artifacts/`、`public-artifacts/`、`prepared.json`、`result.json`、`completion.json` 与发布前后容器快照。成功标记为 `apply.log` 中的 `PERSONNEL_BATCH_PUBLISHED`。
