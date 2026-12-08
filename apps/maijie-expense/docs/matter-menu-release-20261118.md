# 事项分组下拉正式发布（2026-11-18）

2026-11-18 17:36:44（北京时间）根据用户“发布”的授权完成上线。工作台入口：/maijie-expense/release-20261118-matter-menu/。保存当前内容后关闭重开财务报销即可加载，统一预览继续保留。

费用行“移出事项”改为“未分组”，下拉增加“新建分组”。“新增费用默认归入”同步使用相同选项，支持默认未分组。表头加号移入“全部事项”下拉菜单末尾。取消新建保留原选项与筛选并恢复焦点，具体行为见 [修改记录](matter-menu-preview-20261118.md)。

以此前正式源码为基线，只加入费用申请页面、事项分组选择组件和分组浏览器脚本；共享依赖保持此前版本。发布报销前端及工作台入口，无后端部署、数据库迁移或真实业务数据修改。

## 验证

- 使用 scripts/frontend-release.py build，显式指定 server.env.docker 与隔离源码；准备和切换前均执行配置预检。
- 192 个正式构建文件与最终预览逐文件 SHA256 一致；沿用该产物已通过的 64 项组件检查、1440／1024 桌面、390 手机、默认选择、取消／焦点、保存重开、上传、审批只读和打印回归。全部业务 API 模拟。
- 本次重新执行实际 HTTP 缓存回归：保留旧 HTML 时，新工作台模块路径仍正确加载新版资源。
- 上线后核对新旧及根入口缓存头、运行工作台路径、全部 191 个线上资源哈希和旧资源可用性。匿名业务请求被拒绝；相关服务健康，其他容器及运行配置未变化。
- 23 个应用清单静态检查通过（此项跳过 Secret）；准备阶段另行检查了本应用 Secret 文件权限。

## 备份与回退

目录：/usr/local/mj_program_platform/backups/apps/maijie-expense/matter-menu-release-20261118-093352。已验证存储为 /dev/sda XFS，UUID b6a8a116-d267-4755-b300-758729d7750b；保留原前端镜像、经过可读性检查的数据库导出、固定源码和运行配置。

- 新前端镜像：sha256:c0a32125a10d12548a28b57d7918105777beeae3be7ba13baf546489cca35c84。
- 回退命令：该目录 release.py --rollback，包含后续发布冲突检查；回退不覆盖当前业务数据库。
- 证据：result.json、scope-validation.json、source-manifest.json、tested-build.json、build.log、component.log、matter-browser.log、cache.log、publish.log。
- 交互截图位于最终预览目录 backups/apps/maijie-expense/matter-filter-create-preview-20261118/browser/。
