# 本系统全部待发布更改生产发布

发布时间：2026-11-24 16:24:02（北京时间）。版本：`all-pending-20261124-081543`。

## 已上线

本次使用两端完整的当前应用源码冻结副本构建，先前遗漏的独立端 21 个、内部端 18 个前端文件及源后端 11 个文件全部纳入。与旧快照逐文件挑选覆盖的方式已替换为完整构建输入校验，校验清单见发布目录 `source-input-checksums.json` 与 `source-completeness-verification.json`。本次冻结包含独立前端 166、内部前端 159、源后端 169、内部 BFF 83 个文件；测试、依赖目录、缓存、Secret 和生成产物不作为运行源码打包。

- 内部项目“可见范围”：列表、详情、回收站、提议及维护弹窗显示部门和指定人员，待完善状态为“待设置可见范围”；源接口同步返回当前人员名称及启用状态。
- 版本表单：新的居中布局、附件分区及文件夹入口选择状态修复。
- 校方账号：校内身份、姓名／身份／权限原位编辑、我的账号展示及审计文案。
- 保留已上线的文件夹预览脚本转换、按需原字体、Worker／缓存批处理和动态图片修复等现有功能。

源服务 `accounts.0009_school_identity` 已先行应用，增加默认空值的展示字段，保留既有 UUID、权限、业务及附件。没有执行测试业务写入或数据清理。更新源后端、同镜像附件清理进程和两个前端。内部 BFF 的全部当前业务源码与既有运行文件一致，保持原容器；语音运行模块及锁定依赖没有待发布的行为差异，保持运行。

## 发布核验

- 两端类型检查及完整生产构建通过；内部显式使用 `server.env.docker` 配置门禁。候选 Django check、迁移一致性及两端 Nginx 配置检查通过，迁移计划仅包含账号新增字段。
- 正式 HTTPS 页面和 40 个静态文件与完整候选产物逐项 SHA-256 匹配，包括解析 Worker、PDF Worker 及预览引导页。两个健康入口 200；三个更新 Web 容器 healthy、重启计数 0，清理进程 running。
- 源后端全部冻结文件与生产运行内容逐项一致；生产 Django check 与 `migrate --check` 通过。
- 使用真实正式页面和 JavaScript 核验两端“可见范围”表头、部门＋人员摘要、维护弹窗及焦点归还。校方账号字段、编辑、失败保留、确认、焦点及手机布局通过；版本表单、手动入口确认、失败保留、替换撤销及两档桌面／手机布局通过。所有业务请求均拦截到浏览器隔离虚构数据，没有向生产创建验收账号、项目或附件。
- 复用此前已完成的可见范围 40 项、校方身份 27 项源端及 2 项 BFF 专项开发结果，本次没有重复开展全量后端或原生屏幕采集回归。
- 数据库、内部 BFF 和语音容器的 ID、镜像、启动时间保持不变；没有操作 Auth、Portal、共享包或网关。其他观察到的外部容器变化见 `verification.json`。

## 镜像

| 服务 | 镜像 |
| --- | --- |
| source_backend | `mj-prototype-proposal/backend:all-pending-20261124-081543` |
| source_cleanup | `mj-prototype-proposal/backend:all-pending-20261124-081543` |
| source_frontend | `mj-prototype-proposal/frontend:all-pending-20261124-081543` |
| internal_frontend | `mj_program/prototype-management-frontend:all-pending-20261124-081543` |

## 备份与回退

目录：`/usr/local/mj_program_platform/backups/apps/prototype-management/all-pending-20261124-081543`。已确认实际存储为 `/dev/sda` XFS，UUID `b6a8a116-d267-4755-b300-758729d7750b`，目录权限 0700。保存双库转储、旧镜像、兼容新增字段的回退后端、精确配置、冻结源码、校验和及浏览器证据。转储已通过 `pg_restore --list` 检查。

回退命令：`/usr/bin/python3 /usr/local/mj_program_platform/backups/apps/prototype-management/all-pending-20261124-081543/publish.py rollback`。脚本检查发布版本并取得平台发布锁，保留新增字段及其数据，使用兼容字段的旧业务后端；不逆向迁移、不恢复数据库或附件。直接使用旧原始后端不安全：旧模型创建账号时无法为新增非空字段提供默认值。

原预览性能限制继续保留：开发样本首开提升 31.2%，缓存重开提升 6.4% 未达 20% 目标，菜单切换仍有退化记录。本次完整发布不表示这些性能目标已进一步改善。

正式地址：<https://school.hzmaijie.com:4433/>、<https://oa.hzmaijie.com:4433/prototype-management/>。刷新系统页面即可加载本次完整前端。两个离线 HTML 保留已交付的当前成品。
