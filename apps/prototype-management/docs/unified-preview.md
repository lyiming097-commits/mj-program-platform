# 原型管理统一前端预览

日期：2026-11-25。

- 内部平台：https://oa.hzmaijie.com:4433/__preview/start?app=prototype-management
- 校方端／独立后台：https://oa.hzmaijie.com:4433/__preview/start?app=prototype-proposal

先使用具有现有预览资格的平台身份登录。校方工程仍使用其原业务登录；不授予新的业务权限。

两端连接现有生产 API，保存／删除等操作会实际写入正式数据。前端显示与交互验收使用隔离模拟接口；新源码与旧生产后端的能力差异不会通过开发 API 回退掩盖。

5173／5197 独立页面、8003／8004 开发 API、两套开发数据库和附件卷已退役。不要再运行 `compose.development.yaml`；旧 Vite 配置只保留兼容导出，不再配置这些开发 API。源码由平台 `frontend-preview.service` 按需预览，生产容器未随之发布。

完整运维和清理记录位于独立工程 `/usr/local/mj_prototype_proposal/docs/开发与运维/平台统一前端预览.md` 与 `/usr/local/mj_prototype_proposal/docs/开发与运维/独立开发环境退役及统一预览验收-20261125.md`。保持正式构建、离线 HTML、业务权限和原型沙箱不变。
