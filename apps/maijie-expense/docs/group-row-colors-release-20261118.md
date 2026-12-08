# 审批费用明细底色正式发布（2026-11-18）

2026-11-18 14:54:03（北京时间）按用户“发布吧”的明确授权完成正式发布。工作台入口：`/maijie-expense/release-20261118-group-row-colors/`。保存当前内容后关闭重开财务报销即可加载，统一预览继续保留。

## 发布内容

审批费用明细的“已阅／操作”固定列跟随事项整行底色，解决奇偶行及鼠标悬停时的左右色差。问题标记使用统一提示色，取消标记恢复分组颜色；固定列保持不透明，横向滚动时不透出文字。修改限于桌面样式，具体原因见 [修改记录](group-row-colors-preview-20261118.md)。

隔离源码以此前正式发布的固定源码为基线，只替换经预览确认的 `ExpenseDetailDrawer.vue`。业务逻辑、共享依赖及其他产品源码与此前版本一致。本次仅替换报销前端及工作台入口；没有数据库迁移或真实报销数据修改，后端容器保持原版本。

## 验证

- 使用 `python3 scripts/frontend-release.py build --app maijie-expense --env-file server.env.docker --source-root <固定源码目录>` 正式构建，发布准备和切换前分别执行同一生产配置预检。
- 正式产物在 1440／1024／390 完成浏览器验证：六种事项颜色、奇偶行、悬停、横向滚动、固定列不透明、问题标记及取消后恢复，以及手机展示；无浏览器脚本错误。所有业务 API 均为模拟数据。
- 旧入口保留真实浏览器 HTTP 缓存时，新工作台模块路径加载新脚本和本次 CSS 规则；已上线的退回数量与意见仍正常显示。
- 新旧入口及根入口内容一致，缓存头正确；191 个公网资源的 SHA256 与正式构建及运行容器一致，旧哈希资源仍可访问。
- 运行中工作台模块路径已刷新；匿名业务请求拒绝，Auth 绑定注册表保持原状；报销前后端、工作台和网关健康。除报销前端重建及工作台后端原容器刷新注册表外，其他容器及其他运行配置未变化。
- 平台 23 个 manifest 静态检查通过（此项跳过 Secret 文件）；发布准备单独校验了本应用 Secret 权限。

## 备份与回退

备份目录：`/usr/local/mj_program_platform/backups/apps/maijie-expense/group-row-colors-release-20261118-065053`。写入及切换前确认 `/dev/sda`、XFS、UUID `b6a8a116-d267-4755-b300-758729d7750b`。保留旧前端镜像、可读的数据库导出、原 manifest／注册表／运行配置、固定源码、构建与浏览器日志、截图。

- 新前端镜像：`sha256:5cb38ae6b6875c8be3b54b58b63b2b49113ed3420099c0690dd49d3bd14d8170`。
- 原前端镜像：`sha256:4abb3af3968f731736b6e8208bfadebe46120f5b01ef293f8357d09080eb57af`。
- 后端镜像：`sha256:8e9ef29b04dde3c5f8e9525a6d84103a4843d0ede8e7438bc9f7ea96274e88f5`。
- 发布证据：`result.json`、`scope-validation.json`、`source-manifest.json`、`publish.log`；验证：`build.log`、`colors-browser.log`、`cache.log`、`browser/`、`cache-regression/`。
- 回退入口：该目录的 `release.py --rollback`；校验后续版本冲突后恢复旧镜像和入口，保留当前数据库业务数据。

私有 Compose 配置仅留在服务器备份目录。已打开的编辑窗口不会被强制刷新，保存后重新打开即可切换新版。
