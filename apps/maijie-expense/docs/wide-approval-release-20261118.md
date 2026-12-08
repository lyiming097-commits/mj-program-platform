# 宽版报销详情与右侧审批区正式发布（2026-11-18）

2026-11-18 15:14:07（北京时间）按用户“发布把”的明确授权完成正式发布。工作台入口：`/maijie-expense/release-20261118-wide-approval/`。保存当前内容后关闭重开财务报销即可加载，统一预览继续保留。

## 上线内容

桌面报销详情默认占可用窗口约 96% 宽度，审批流程与意见始终位于费用明细右侧，两侧独立滚动。窗口缩窄或手动拖动时继续并排，重新打开恢复宽版；手机沿用原布局。具体行为见 [预览记录](wide-approval-preview-20261118.md)。

以此前正式固定源码为基线，只加入经确认的 `ExpenseDetailDrawer.vue` 和两份现有浏览器脚本。共享依赖及其他产品源码保持此前版本；本次替换报销前端及工作台入口，没有后端部署、数据库迁移或真实报销数据修改。

## 验证

- 使用 `python3 scripts/frontend-release.py build --app maijie-expense --env-file server.env.docker --source-root <固定源码目录>` 正式构建，发布准备和切换前均执行生产配置预检。
- 正式构建的全部 192 个文件与已通过浏览器检查的预览产物逐文件 SHA256 一致，因此沿用该产物的 9 个浏览器尺寸场景结果；等价证据保存在 `artifact-equivalence.json`。
- 布局覆盖 1920／1440／1024／768／390：默认宽度、右侧位置、640px 手动缩窄、窗口变化、独立滚动、固定概览、核对定位、筛选排序分页和手机回归。已阅场景覆盖 1920／1440／1024／390：固定列、批量已阅、失败保留、问题标记、权限及旧后端保护。业务 API 全部模拟。
- 本次重新执行真实 HTTP 缓存回归：保留旧入口缓存时，新工作台模块路径仍加载新脚本和右侧审批布局样式；已上线的退回数量与意见正常显示。
- 新旧入口和根入口内容一致，缓存头正确；线上 191 个资源哈希与正式构建及运行容器一致，旧哈希资源仍可访问。
- 工作台运行中模块路径正确，匿名业务请求被拒绝；Auth 绑定注册表保持原状。报销前后端、工作台和网关健康，其他容器及其他运行配置未变化。
- 23 个平台 manifest 静态检查通过（此项跳过 Secret 文件）；发布准备单独校验了本应用 Secret 权限。

## 备份与回退

目录：`/usr/local/mj_program_platform/backups/apps/maijie-expense/wide-approval-release-20261118-071004`。写入及切换前确认 `/dev/sda`、XFS、UUID `b6a8a116-d267-4755-b300-758729d7750b`。保留旧前端镜像、经过可读性检查的数据库导出、原 manifest／运行配置／注册表、固定源码、构建及验证日志。预览阶段的浏览器截图保留在预览记录所列目录。

- 新前端：`sha256:7b9347876e948c914ed25ec0812b1c6a937f135855ecd84444c4c1fb9ff64ae9`。
- 原前端：`sha256:5cb38ae6b6875c8be3b54b58b63b2b49113ed3420099c0690dd49d3bd14d8170`。
- 后端：`sha256:8e9ef29b04dde3c5f8e9525a6d84103a4843d0ede8e7438bc9f7ea96274e88f5`，发布前后容器一致。
- 证据：`result.json`、`scope-validation.json`、`source-manifest.json`、`artifact-equivalence.json`、`publish.log`、`build.log`、`layout-browser.log`、`reviews-browser.log`、`cache.log`。
- 回退入口：本目录 `release.py --rollback`，检查后续版本冲突后恢复旧镜像和入口，保留当前数据库业务数据。

私有 Compose 配置仅保留在服务器备份目录。已打开的编辑窗口不强制刷新，保存后重新打开即可切换新版。
