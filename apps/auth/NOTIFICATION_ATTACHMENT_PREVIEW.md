# 通知附件在线预览

2026-11-05 00:30:48（北京时间）：已按用户“部署”指令正式发布 Auth 和 Portal 前端。

预览入口：`https://oa.hzmaijie.com:4433/__preview/`，选择后台管理，再进入“消息工具 → 通知”。使用现有平台系统管理员登录及原有通知权限。首页提醒可选择门户预览；统一预览健康检查返回 200，门户预览已能编译共享附件组件。预览连接正式 API，保存、上传和发布仍是真实业务操作。

## 行为

- PDF 和图片文件名可点击，在当前页面打开附件预览；通知编辑器、详情、发布前后效果弹窗、门户提醒均使用同一共享组件。
- PDF 支持上一页、下一页、缩放和重置；图片支持缩放和重置，原下载入口保留。
- 刚选择的 PDF/图片在上传和保存前就能预览；发布效果弹窗保留本地 File，不为预览上传、保存、发布或提交完成记录。
- 已保存附件通过应用既有 API 客户端携带当前会话读取，权限失败显示原因，可重试。Auth 新增原始响应读取方式，保留既有 Cookie 校验、同身份重试、钉钉重登和令牌刷新。
- 关闭按钮、Esc 或完整遮罩点击只关闭当前附件预览；返回原通知并还原焦点。拖动跨越遮罩边界不关闭，关闭释放临时 Blob URL 和 PDF 任务。
- 后台发布效果弹窗中的附件预览使用上层展示，底层弹窗保持挂起。手机页面及未传入预览配置的附件字段保留原行为。
- 支持格式沿用服务端白名单：PDF、PNG、JPG/JPEG/JFIF、GIF、WebP、BMP、AVIF、ICO；其它格式沿用下载行为。

## 实现

- 共享预览：`packages/platform-ui/src/PlatformNotificationAttachmentPreview.vue`。仅由需要 PDF 的入口直接导入，避免其它使用平台 UI 的应用新增 PDF 依赖。
- 门户原预览组件保留为适配器，传入原 API 客户端；后台传入 Auth API 客户端。
- `PlatformAttachmentField` 增加可选预览判定及事件，默认行为保持不变。`PlatformNotificationReminder` 的发布效果模式使用与首页相同的附件预览插槽，移除新窗口打开。
- Auth 使用与 Portal 相同的 `pdfjs-dist@4.10.38`。两端将 worker 输出为 `.js` 并本地发布字体及 CMap；Vite 排除 PDF.js 的依赖预打包，避免 worker URL 被误作模块优化。

## 验证

所有业务 API 均使用模拟响应，未发送真实通知或修改真实数据。

通过：

- Auth、Portal 生产构建。
- Auth 会话恢复及同步：9 项，新增二进制响应未被读取、同身份恢复重试和附件权限错误检查。
- 分级通知及附件浏览器：7 项；开发 Vite 和实际生产构建各通过一轮，覆盖 1440/1024、编辑器本地 PDF/图片、发布效果弹窗、已发布详情、Cookie、失败重试、焦点归还、无新窗口、无上传/写入。
- 原通知编辑浏览器：27 项。
- 登录通知隔离浏览器：7 项，登录页及回调不请求通知，保留原登录流程。
- 门户通知浏览器：13 项；开发 Vite 和实际生产构建各通过一轮，保留 390 手机端回归，并检查 PDF 内容渲染、翻页、缩放、遮罩拖动、下载及不写已读。
- 遮罩静态检查、共享基础 9 项、其它应用代表 14 项、商城 Dialog/Drawer/MessageBox/Workbench/Roles/PDF 检查。

独立 CRM 遮罩回归仍有既有错误：模拟模块 `crm-test-platform` 未导出 `PlatformDetailDrawer`，三个测试页面未能启动。错误与通知预览无调用关系，未修改 CRM。

日志：`.runtime/notification-attachment-*.log`。视觉截图：`.codex-artifacts/notification-recipient-levels/attachment-{pdf,image}-{1440,1024}.png`，PDF 截图包含第二页及 125% 缩放；门户截图保留在 `.codex-artifacts/notification-reminder/`。


## 正式部署结果

- 完成时间：2026-11-05 00:30:48（北京时间）。
- 版本：`notification-attachments-20261105-002613`。
- 更新服务：`mj_auth_frontend`、`mj_portal_frontend`，均为 healthy。
- 部署前已备份旧镜像、原运行配置、固定构建源码及 Auth/Portal 数据库；两个数据库归档均通过 `pg_restore --list` 验证。
- 候选镜像浏览器检查：Auth 42 项、Portal 13 项，共 55 项通过。实际线上网关分级通知/附件与门户提醒检查 20 项通过；业务 API 均为隔离模拟，未发布真实通知或写入已读/确认记录。
- 公网 HTTPS 校验：17 个页面及资源与当前运行镜像逐字节一致，包含入口 JS/CSS、通知功能分包、PDF 渲染器、JavaScript worker、中文 CMap、标准字体；未登录通知 API 返回 401。
- Auth readiness 的数据库、缓存、任务队列、同步 worker/scheduler、钉钉配置全部正常。
- Auth/Portal 后端、数据库、网关及所有其它原有容器 ID 保持不变；运行 Compose、Nginx 配置和应用注册表文件哈希保持不变。未执行数据库迁移。
- 发布目录：`.runtime/notification-attachments-20261105-002613/`。`result.json`、`public-static-verification.json`、`production-browser.log` 保存发布及核验结果；`source-manifest.json` 和 `source.tgz` 保存固定构建输入。
- 回滚记录：同目录 `rollback.json`、`compose-rollback.json`；旧镜像保留为 `mj_program/<service>:before-notification-attachments-20261105-002613`。本次仅更新前端，回滚前端不需要恢复数据库。
