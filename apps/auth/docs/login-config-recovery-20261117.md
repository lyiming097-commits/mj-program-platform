# 2026-11-17 生产登录参数恢复

北京时间 10:54 完成 Auth 前端紧急修复。用户明确要求直接恢复生产后执行发布；只替换 Auth 前端，保留运行配置、网络地址、已发布国家目录页面和已有静态资源。Auth 后端、数据库、CRM、门户及网关容器 ID 均未变化，网关仅执行配置检查和 reload。

## 原因

当日客户国内／国外地址版本的隔离构建脚本直接执行 `npm run build`，只继承进程环境，未载入 `server.env.docker` 的公开前端配置。隔离目录也没有 `.env` 文件，造成 `VITE_DING_CORP_ID` 和 `VITE_DING_CLIENT_ID` 在正式 JavaScript 中成为空字符串。

生产环境文件和后端凭据没有丢失，Auth 实际获取钉钉应用令牌成功。问题发生在前端打包阶段；重启不会为已生成的 JavaScript 补充环境变量。手机免登在申请授权码之前报缺少 corpId，电脑浏览器无法初始化扫码组件。已有登录测试在 URL 中携带模拟 corpId，未覆盖无参数入口，因此未发现此问题。

## 修复

- 以本次已发布的隔离 Auth 源码为基线，仅添加构建校验，显式传入生产公开参数重新构建；没有将工作树其他业务改动混入修复镜像。
- `frontend/scripts/login-build-config.mjs` 在 Vite 构建时检查企业 ID、应用 ID，缺失、空白或占位符立即失败；生产模式拒绝开启开发登录。Vite 开发服务器保持可运行。
- `frontend/tests/login-entry.browser.test.mjs` 从没有 corpId 查询参数的 `/auth/` 开始，覆盖手机钉钉、电脑钉钉、浏览器扫码以及过期会话重新登录。可通过 `AUTH_LOGIN_ENTRY_STATIC_DIR` 测试候选静态资源，或 `AUTH_LOGIN_ENTRY_BASE_URL` 测试正式静态资源。
- 当前镜像 `sha256:055703f21fe50b5ea5cd7e13d2120037efe5c0c62fc461c6d76b35149ffebea0`，公网入口 `/auth/assets/index-pyprwlP7.js`。
- `mj_program/auth-frontend:server` 已指向修复镜像，并与标准生产 Compose 配置核对一致，避免后续 `up` 重用故障镜像。
- Auth 本机预览使用忽略提交的 `.env.development.local`，只包含五项公开前端配置，开发登录关闭；不包含应用 Secret，不改变预览鉴权和业务权限。

## 验证及边界

11 项构建参数、OAuth state 和 API 会话恢复单元测试通过；缺失参数时执行真实 Vite 构建确认失败。候选与公网实际静态资源各通过 4 个登录场景。浏览器回归模拟 SDK 和全部 API，因此未向生产提交模拟授权码，也不等于已完成真实手机人员登录验收。

发布后验证公网 HTML 和主 JS 与候选文件一致，原入口静态资源仍可访问；Auth 前端健康、后端 ready 正常；容器运行配置保持一致；标准生产镜像引用及构建参数检查通过。

另用全新浏览器会话直接打开公网登录页，加载真实钉钉 SDK（没有模拟接口）：`DTFrameLogin` 已加载、扫码 iframe 已创建，页面正常显示扫码入口且没有缺参提示；匿名会话校验正常返回 401。记录见 `real-scan-check.json`。真实手机人员免登仍需在用户钉钉客户端完成。

第一次切换后的配置比较错误地把环境变量列表顺序当成差异，触发了自动回滚。改为按变量集合比较后重新切换并完成验证；两次操作均未修改数据库或业务配置。

## 备份与证据

旧镜像、旧源码、候选源码和运行配置位于 `backups/apps/auth/login-config-20261117/`。写入前核对底层为 `/dev/sda` 的 XFS，UUID `b6a8a116-d267-4755-b300-758729d7750b`；备份大小及 SHA-256 记录在修复清单中。此次仅替换静态前端，没有数据库迁移或数据回滚。

故障证据：`.codex-artifacts/auth-login-audit-20261117/report.md`。

修复证据：`.codex-artifacts/auth-login-fix-20261117/manifest.json`、`candidate-browser.log`、`production-browser.log`、`production-verification.json`、`real-scan-check.json`。`deploy.py` 包含旧镜像自动回滚及其他容器未替换检查；运行配置保存在新盘私有备份目录中。

后续构建应经标准生产 Compose 的 build args 注入环境；隔离源码构建也必须显式传递公开前端参数，不能把容器运行时配置或后端 ready 当作前端登录配置验收。
