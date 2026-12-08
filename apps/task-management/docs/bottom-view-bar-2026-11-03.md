# 桌面底部视图栏裁切修复与发布

用户在完成排查和修复后明确要求“直接改，改完部署”。已于上海时间 2026-11-03 19:21 完成正式上线验证。

## 原因与修复

门户顶部占 56px，任务工作区原有 `min-height: 680px`，外层禁止滚动。门户网页可用高度为 719px 时，38px 高的底栏只露出 21px；高度不超过 698px 时完全裁切。

桌面断点 `min-width: 768px` 内将工作区最小高度改为 0，由画布缩小适配实际空间；保留底栏现有固定高度和单屏／双屏布局。窄屏原有规则不变，不修改任务数据、权限或视图显隐逻辑。

## 发布范围与恢复点

- 发布基于当前线上 `master-tree-20261103-v1` 的源码与构建输入快照，只加入上述四行 CSS；源文件差异保存在备份目录 `source-diff.txt`。未包含工作区其余待发布功能。
- 新镜像：`mj_program/task-management-frontend:bottom-bar-20261103-v1`。
- 新镜像 ID：`sha256:2dc0e73e9d374cba5ac608d1bc6f03c7bdfb626488f350be41fde6dd9e0215bc`。
- 原镜像：`mj_program/task-management-frontend:master-tree-20261103-v1`，另保留 `before-bottom-bar-20261103-v1` 标签。
- 备份目录：`backups/apps/task-management/bottom-bar-20261103-v1/`，含原静态资源、源码构建快照、运行配置、回滚覆盖配置、容器元数据及发布日志。
- 任务库备份 `task-management.dump` 已通过 `pg_restore --list` 校验；SHA-256 为 `2107357016f9a62b7f85f8cadb2c22641eeec932517d151e9922bdf4877f93a6`。本次没有迁移或业务写入，未做数据库恢复演练。
- 通过平台变更锁，仅重建任务前端。部署前后全部原有容器对比确认后端、后台服务、数据库及其他应用均未重建。
- 需要回退时使用备份目录的原 Compose 配置和 `rollback.override.yaml`，只切回任务前端旧镜像，不回灌数据库。

## 验证

- 新增 `frontend/tests/bottom-view-bar.browser.test.mjs`：修复前在 1356×719 稳定失败，修复后通过。
- 覆盖门户顶部占位后的 719／698／660／600／400／900px 高度、窗口往返缩放、全部底栏按钮边界与命中、切换视图、视图管理、并列双视图及关闭、独立打开、窄屏原规则。
- 当前源码生产构建成功；发布快照的 Docker 构建成功，保留原有大包提示。
- 发布镜像先在独立容器验证，再使用 `TASK_BOTTOM_VIEW_BASE_URL=https://oa.hzmaijie.com:4433` 验证正式静态资源，浏览器业务 API 全部模拟。日志为 `staged-browser.log`、`published-browser.log`。
- 正式资源 `index-C0SPkBCB.js`、`index-DhwLhu0G.css` 与发布镜像逐字节一致；HTML 保持不缓存，哈希资源沿用长期缓存。
- 前端、后端、后台服务健康；公网 live／ready 正常，未登录读取工作区仍返回 401。汇总见备份目录 `deployment-result.json`。

已打开的页面刷新，或关闭任务应用页签后重新打开，即可加载新布局。
