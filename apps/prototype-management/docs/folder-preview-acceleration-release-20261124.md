# 原型文件夹预览加速生产发布

发布时间：2026-11-24 13:40:01（北京时间）。版本：`folder-preview-speed-20261124-053233`。

## 已上线

- 独立后台、校方桌面及内部平台采用批量压缩读取，最多 32 文件／8 MiB，每次最多两个资源请求；超过批次大小的单文件仍走原接口。
- 复用 300 MiB 标签页内存预算保存原始资源和纯转换结果，按当前身份、附件及上下文隔离；导航／动态读取继续鉴权，失权及身份切换清理。刷新后重新读取。
- HTML／JS／CSS 转换和批次解压交给专用同源 Worker，失败可回退主线程。保持原字体并等待字体就绪；没有恢复 ZIP 上传，也没有新增域名、端口或预览服务。
- 源端和 BFF 已同步只读批量二进制接口，保留学校、部门、个人名单、草稿和回收站范围。

刷新系统页面后重新打开原型即可，无需重新上传文件夹或重新选择入口。两个离线 HTML 继续使用此前已更新的本地读取／内嵌 Worker，不访问生产业务接口。

## 发布核验

- 两端从当前生产源码快照加入本次批准文件后重新类型检查、构建；内部显式读取 `server.env.docker`，共享 UI 采用上一生产快照。没有将工作树中的其他应用修改带入镜像。
- 四个 Web 容器 healthy，源附件清理进程 running，重启计数均为 0。源后端、清理进程、源前端、内部 BFF 和内部前端更新；双库容器 ID、镜像和启动时间保持不变。没有新增迁移；没有操作 Auth、Portal、网关、语音或其他应用。
- 正式 HTTPS 两个页面和 40 个静态文件逐项匹配候选产物，包含解析 Worker、PDF Worker 和动态资源。两个公开健康入口 200；三条公开批量 API 匿名请求均被拒绝；受信内部 API 在公网仍为 404。后端覆盖文件与冻结源码的 SHA-256 相符。
- 以正式 HTTPS 静态页面和实际浏览器策略验证两端 Worker 确实启动。业务 API 全部隔离拦截到只读副本，覆盖文件夹首页、原字体、重新加载、跨 HTML 导航、提议上层表单取消后原 iframe 保留，没有生产业务写入。
- 正式页面的隔离资源副本首屏均为 15／15 次读取请求（内部／独立），原始 19,696,229 字节，传输 13,828,728 字节。内部首次 15.23 秒，独立首次 18.46 秒；这是只读夹具的本次记录，不是实际公网 API 的性能承诺。重新加载及跨页资源重传均为 0，仍需鉴权和执行原型脚本。
- 沿用本次开发的 23 项资源／缓存测试、3 项源端权限测试、2 项 BFF 测试及 9 项 Worker／回退断言；没有扩大到全量业务测试或原生设备共享测试。

## 镜像

| 服务 | 当前镜像 |
| --- | --- |
| source_backend | `mj-prototype-proposal/backend:folder-preview-speed-20261124-053233` |
| source_cleanup | `mj-prototype-proposal/backend:folder-preview-speed-20261124-053233` |
| source_frontend | `mj-prototype-proposal/frontend:folder-preview-speed-20261124-053233` |
| internal_backend | `mj_program/prototype-management-backend:folder-preview-speed-20261124-053233` |
| internal_frontend | `mj_program/prototype-management-frontend:folder-preview-speed-20261124-053233` |

## 备份与回退

目录：`/usr/local/mj_program_platform/backups/apps/prototype-management/folder-preview-speed-20261124-053233`，实际落盘 `/dev/sda` XFS，UUID `b6a8a116-d267-4755-b300-758729d7750b`，私有目录权限 0700。保存旧镜像、双库只读转储、精确 Compose／环境引用、冻结源码、补丁、候选及正式页面证据。转储通过 `pg_restore --list` 校验，校验和见 `backup-checksums.json`。

没有数据库迁移，通常仅回退本系统镜像与镜像引用；不恢复数据库或附件，避免覆盖新业务。操作见目录中的 `ROLLBACK.md` 和带版本检查及发布锁的 `rollback.py`；遇到后续发布会拒绝自动回退。上一发布为 `folder-preview-loading-20261124-030817`。

公开入口：<https://school.hzmaijie.com:4433/>、<https://oa.hzmaijie.com:4433/prototype-management/>。开发入口继续保留 5173／5197。

源码和接口说明：[文件夹预览加速](folder-preview-acceleration.md)。精确运行版本以源工程 `/usr/local/mj_prototype_proposal/docs/生产发布/当前发布清单.json` 为准。
