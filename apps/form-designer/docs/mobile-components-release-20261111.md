# 手机审批入口及表单组件修复正式发布（2026-11-11）

用户确认“发布吧”后，已正式更新 Portal 与审批前端。手机首页的四类个人审批、发起流程及新版审批入口已接通；设计器预览的评分、日期区间和必填数值修复同时上线。

正式入口：https://oa.hzmaijie.com:4433/__preview/exit 。此入口退出预览并保留平台登录。手机审批在当前 WebView 内打开，沿用原业务权限；桌面继续使用首页侧栏和原应用标签。

## 发布范围

以 `.runtime/approval-unified-drafts-20261111-025304/source` 的上一正式版为基础，仅叠加 4 个业务文件及 3 个测试／测试支持文件。业务文件是 Portal 的 `PortalApp.vue`、`portal-approvals.css`，审批的 `Designer.vue`、`platform-shell.css`。冻结前已核对四个修改前快照与正式基线完全一致，未将其他工作树修改带入发布。

本轮不部署后端或数据库迁移。审批后端镜像继续为 `ee7accb64c7e676431749969ed46c66eee6153e7c51b54b9cdb2f7b6932c93e8`，审批权限、流程自身的发起限制及操作审计继续生效。

## 发布与回退准备

发布目录：`.runtime/approval-mobile-components-20261111-045003/`。

| 服务 | 新镜像 SHA256 | 原镜像 SHA256 |
| --- | --- | --- |
| Portal 前端 | `33df7074af49b89431628df438a11c1d49fb82db02b98f2f8ac7cd9a13b0788d` | `eb225354b1344802afebe5369a06d21efb3d4a9f032c07e33b41bb1ce914d23f` |
| 审批前端 | `e8dc6df1b416b769400a7b9f6ad8f6bef22f1834ca34fab2998b6d165e538d51` | `72e35477a5fb89fcded4ab7de013a2364bd986b6516b51c7d41a4f5b4437fb7e` |

Portal 数据库备份 36,075 字节、审批数据库备份 26,237 字节，均通过 `pg_restore --list` 校验；备份摘要记录于 `prepared.json`。`previous/` 保留当时运行配置，私有回退配置为 `rollback.private.json`。新镜像保留旧哈希静态资源，兼容已打开页面。

发布取得平台变更锁，对两个前端分别执行 `up --no-build --no-deps`，随后检查并重载网关。源码、产物、运行配置和旧容器版本均在切换前核对。`containers-before.json` 与 `containers-after.json` 确认无关服务的容器 ID 与镜像未变，未重写运行配置。

## 验证

- 冻结源码的两个生产构建通过，审批构建包含 TypeScript 检查。
- 正式构建浏览器检查：审批首页 42／42、组件与上传 10／10 通过，无跳过。
- 正式网址加载线上静态资源复验：审批首页 42／42、组件与上传 10／10 通过，无跳过。发布后手机“首页 → 填写／查看／处理”完整路径及手机导航遮挡检查通过。
- 正式网页入口与 JS/CSS 哈希和发布包一致，网关、审批 API、两个前端健康；匿名访问审批目录与 Portal 模块接口仍返回 401。
- 手机检查使用 320／390px 触屏和 Android／iOS 钉钉 User-Agent，涵盖入口、填写、草稿、提交、详情、待办处理及旧收藏。真实手机钉钉客户端、原生拍照与文件选择器未在本轮实测。
- 浏览器业务 API 使用隔离模拟响应或运行正式后端镜像的测试 PostgreSQL；未产生生产测试审批、未修改真实权限。

日志：`portal-build.log`、`approval-build.log`、`built-portal-browser.log`、`built-components-browser.log`、`public-portal-browser.log`、`public-components-browser.log`、`apply.log`。源码范围与完整哈希见 `approved-source-changes.json` 和 `source-manifest.json`，发布成功状态见 `result.json`，最终时间及验收结果见 `completion.json`。隔离测试 API、临时 PostgreSQL 和测试网络均已清理。

## 回退

运行 `python3 .runtime/approval-mobile-components-20261111-045003/release.py --rollback` 可恢复上一前端镜像并检查健康。脚本会拒绝覆盖后续其他前端发布。前端回退不恢复数据库，避免覆盖后续业务数据。
