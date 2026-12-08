# 统一前端预览空白修复

日期：2026-11-25。适用于内部原型管理统一前端预览；独立工程同步开发配置。

## 原因与改动

`frontend-preview` 日志显示，原型管理的 Vite 在 04:08 UTC 多次启动后退出，错误为 `ENOSPC: System limit for number of file watchers reached`。错误路径位于 `frontend/tests/artifacts/` 下的历史浏览器测试缓存。此时宿主机同一用户已有约 49.4 万个文件监听，接近 498788 的上限；原型开发进程还会监听约 4900 个文件。

两端 Vite 的 `server.watch.ignored` 排除 `tests`、`test-results`、`playwright-report` 和 `dist`。不删除现有文件，不提高系统限制，不修改业务源码、权限、共享包、网关或生产容器。内部开发配置继承同一基础配置；正式构建不使用开发文件监听。

## 核验

- 原有内部开发进程自动重启后，监听数由约 4900 降至 175；校方开发进程为 183。
- 按统一预览的 `MJ_FRONTEND_PREVIEW=1` 模式启动独立的本机 Vite，持续提供页面及模块，无监听超限退出。
- Chromium 在 1440×960、1024×768 加载该模式页面，注入正式页面 CSP，并使用浏览器隔离演示接口；校方项目及内部项目页签均显示，无页面异常或 HTTP 失败。热更新 WebSocket由测试转发至本机服务；本机 HTTP 测试地址与正式 HTTPS 的端口差异会产生直接连接的 CSP 控制台提示，不影响页面核验。
- 原有 5173、5197 开发入口均返回 HTTP 200。没有使用真实账号或写入正式业务数据。

脚本和报告：`/tmp/prototype-unified-preview-smoke.mjs`、`/tmp/prototype-unified-preview-smoke.json`；截图：`/tmp/prototype-unified-preview-1440.png`、`/tmp/prototype-unified-preview-1024.png`。

## 访问

统一预览入口：<https://oa.hzmaijie.com:4433/__preview/start?app=prototype-management>。现有预览服务会在有权限的下一次请求中按更新后的配置启动本 App，无需重启其他应用。

该入口仍使用正式 API；新增、编辑、删除等业务操作会实际生效。此次只核验前端显示，未通过真实登录会话执行线上端到端业务操作。
