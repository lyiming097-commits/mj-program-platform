# 文件夹预览通用优化生产发布

发布时间：2026-11-24 16:07:06（北京时间）。版本：`folder-preview-generic-20261124-080057`。

## 已发布范围

仅更新校方／独立后台和内部平台两个前端容器。从上一生产源码快照加入本次批准文件，保持既有共享 UI；没有混入其他尚未发布的账号、项目授权或业务表单修改。

- 脚本轻量 AST 扫描，确有需要才执行导航改写及完整 Babel 处理。
- 原字体按实际内容及样式读取，保留首屏字体就绪等待。
- 批量 Worker 资源／转换缓存通信，纯文档快照与原资源继续共用 300 MiB 标签页内存预算，编译器版本 `folder-compiler-v4`。
- 一并发布动态插入图片在隔离策略下被误拦截的修复。

原有批量传输限制、权限逐次检查、提议及采集能力继续保留。无需重新上传文件夹或重选入口，刷新系统页面后重新打开预览即可。

## 验证结果

两端类型检查、生产构建和候选 Nginx 配置检查通过；内部显式使用 `server.env.docker` 配置门禁。两端前端容器 healthy、重启计数 0。正式 HTTPS 页面及 40 个静态文件逐项匹配候选校验和，包括解析 Worker、PDF Worker 和预览引导页；两个健康入口均为 200。

正式页面的两个只读隔离浏览器闭环通过：文件夹预览、原字体、Worker 启动、重新加载、跨 HTML 导航及新增提议取消后原型状态保留。业务 API 全部拦截到本地只读副本，没有生产业务写入。本次只做上线所需核验，复用已有专项开发结果，没有开展全量业务回归或重新测量性能目标。

源后端、清理进程、内部 BFF、两个数据库和语音容器的 ID、镜像及启动时间不变。本次无迁移，未修改 Auth、Portal、共享包或网关。

## 已知性能限制

开发环境 395 文件样本三次中位数：首开 15.985 → 10.999 秒（提升 31.2%），传输减少 38.9%；缓存重开 5.995 → 5.613 秒（提升 6.4%，未达到 20% 目标）。菜单切换仍有退化记录。本次按用户发布指令上线，并不表示全链路性能目标全部达标。具体数据见 [性能与开发记录](folder-preview-generic-optimizations-20261124.md)。

## 镜像与回退

| 服务 | 镜像 |
| --- | --- |
| source_frontend | `mj-prototype-proposal/frontend:folder-preview-generic-20261124-080057` |
| internal_frontend | `mj_program/prototype-management-frontend:folder-preview-generic-20261124-080057` |

回退目录：`/usr/local/mj_program_platform/backups/apps/prototype-management/folder-preview-generic-20261124-080057`。已确认写入 `/dev/sda` XFS，UUID `b6a8a116-d267-4755-b300-758729d7750b`；保存旧前端镜像归档及 SHA-256、精确 Compose、镜像引用、冻结源码、补丁和发布证据。旧版本为 `folder-preview-speed-20261124-053233`。

回退命令：`/usr/bin/python3 /usr/local/mj_program_platform/backups/apps/prototype-management/folder-preview-generic-20261124-080057/publish.py rollback`。脚本带平台发布锁及版本检查，只恢复两个前端和镜像引用。没有数据库变化，不应恢复数据库或附件。

首次发布核验因默认 `/usr/local/bin/python3` 缺少 SSL／HTTPS 支持触发自动回退，旧容器恢复健康；随后使用 `/usr/bin/python3` 重新发布并通过核验，脚本已增加 SSL 前置检查。第一次记录保存在 `first-attempt-*`。

正式地址：<https://school.hzmaijie.com:4433/>、<https://oa.hzmaijie.com:4433/prototype-management/>。开发地址继续保留 5173／5197；两个离线 HTML 保持已交付成品。
