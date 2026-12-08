# 旧版售后对比门户入口发布

2026-11-17 06:38 UTC，经用户“发布”授权，正式桌面门户新增“其他应用 → 旧版售后对比（只读）”。

- 门户直达：<https://oa.hzmaijie.com:4433/?app=after-sales-history>
- 旧版环境：<https://oa.hzmaijie.com:4433/__preview/after-sales-history/>
- 新版：<https://oa.hzmaijie.com:4433/after-sales-2/>

本次发布的是正式门户入口，仍使用已验收的独立历史环境及现有受限准入，不依赖全站预览 Cookie。未发布新的 `/after-sales-history/` 或 `/api/after-sales-history/` 路由，未新增人员授权。业务请求继续验证旧版角色、当前新版访问权限与 CRM 范围；新增查看人员及范围仍需明确后按原流程授权。

正式门户从现有受限模块接口只提取历史入口；无资格、关闭或服务异常时隐藏该入口，门户其他功能正常加载。其他待发布模块不会出现在正式门户，手机入口不变。历史服务持久化 `unless-stopped` 重启策略，预览代理已有 systemd 开机启动。

## 发布与验证

隔离源码基于当前线上门户镜像对应的 `production-scheduling/release-20261117-032437/portal-source`，只新增历史入口加载逻辑。通过 `frontend-release.py check/build --app portal --env-file server.env.docker --source-root ...` 显式生产配置检查和构建；未混入当前工作树其他修改。

只重建门户前端，其他容器 ID 保持不变。正式镜像：`sha256:83ae9ccdbc08145602f3bd49c849d377e3168eb696db11a9c750ca39b9ac103a`。

- 候选与公网实际静态资源均通过 5 场景浏览器检查：准入后显示与点击/刷新、无资格、关闭、服务异常、手机隔离；其他待发布模块不泄漏，不设置全站预览 Cookie。浏览器身份/API 均为隔离模拟，不代表真实用户登录验收。
- 历史后端 10 项探针检查通过，包括角色/撤销/CRM 越权、写请求拒绝、数据库只读、列表详情附件；测试前后全部历史业务表摘要相同。身份及 CRM 仅在测试进程模拟。
- 公网门户与新版资源返回 200；未登录历史页面及 API 均返回 401；门户前端健康正常。未使用真实账号操作业务或变更权限。

## 备份与回退

发布目录：`backups/apps/after-sales-history/portal-release-20261117-063635/`。写入前核验 `/dev/sda` XFS UUID `b6a8a116-d267-4755-b300-758729d7750b`。保存旧镜像、对应源码、运行配置、容器信息、发布范围补丁及构建/验证日志。此次没有业务数据库或附件变更。

旧门户镜像：`sha256:8d015da89f39d33d92c73c26b6eb722f3fad00cf234a46c809bd6a72e94df9bf`。回退时先确认无后续门户发布，再恢复旧镜像标签，仅重建 `portal-frontend`，不恢复业务数据。临时关闭历史环境可将 `.runtime/after-sales-history-preview.json` 的 `enabled` 置为 false；刷新门户后入口消失，已打开的历史页面/API 拒绝继续访问。下线仍按主 README 停止专用服务，不删卷、不回灌数据。
