# 到货跟进页头页签调整

发布状态更新：已随 `all-pending-20261118-151602` 正式发布并完成上线核验，迁移截至 0089。下文“尚未发布／待确认”为实施时点记录；以[最新正式发布记录](deployment-all-pending-20261118-151602.md)为准。

2026-11-18。本次仅交付桌面前端布局及统一预览，尚未正式发布。

## 调整范围

- 移除桌面到货跟进页头的标题、说明和面包屑，将“到货跟进 / 单据制作”移至原页头左侧。
- 刷新、导出及到货跟进原有操作继续位于右侧；空间不足时沿用页头换行规则，不遮挡操作。
- 单据制作内部的“待制单物料 / 已制采购单”保持原位置。
- 复用 `PurchasePlanSectionTabs`，保留原生按钮、可访问名称和 `aria-pressed`；桌面通过现有 `route` 导航及离开保护切换，仍由 `planSection` 保存状态。
- `WorkspaceHeader` 增加可选 `heading` 插槽，默认标题逻辑保持；手机继续在内容区显示工作区页签，委外跟进保持标题。

无后端、API、数据库或运行服务调整。其他会话的未发布修改保留，未借本次预览发布。

## 验证与证据

证据目录：`backups/apps/procurement-management/arrival-header-tabs-20261118-055741/`。写入前确认 `/dev/sda` XFS 和 UUID `b6a8a116-d267-4755-b300-758729d7750b`；保存修改前文件、逐文件摘要、差异、隔离源码、构建和浏览器日志。

- 显式生产配置隔离构建通过：`python3 scripts/frontend-release.py build --app procurement-management --env-file server.env.docker --source-root <证据目录>/source`。原有大分包提示仍存在，无构建错误。
- 使用隔离 Django API 和一次性数据库，检查 1440、1024、768px：页头只有一组工作区页签、无旧标题区域、按钮无遮挡；键盘 Enter 切换、URL 恢复、刷新和内层页签均通过。390px 保留手机原入口和筛选；委外跟进标题保留，无页面脚本错误。
- 定向检查结果及截图：`browser/header-verification.json`、`browser/documents-header-1440.png`、`browser/documents-header-1024.png`、`browser/documents-header-768.png`、`browser/documents-header-mobile-390.png`、`browser/arrival-header-*.png`。
- 383 项前端单元测试通过，见 `unit.log`。
- 扩展浏览器回归 8 项中 6 项通过：包含到货分页、账套切换、待制单 1440/1024px 筛选和导出、手机及迟到响应隔离。原始日志 `regression.log`，未将失败检查计为通过。
- 两项扩展检查未通过：到货详情首次在 15 秒内未显示，单独复测已打开详情，但后续筛选请求次数为 2 而夹具期望 1（`detail-recheck.log`）；已制采购单测试在直接调用制单 API 时，被当前隔离后端的预采购负责人规则拒绝，未进入其浏览器步骤。此次隔离后端取当前工作树，包含正式版尚未发布的其他开发，不能据此声称配套业务全套通过。未修改测试期望、放宽权限或发布其他修改。
- 统一预览服务健康，四个受影响 Vue 模块可编译返回 HTTP 200，见 `preview-modules.json`。生产身份验证及业务权限继续由原服务执行；本次未用真实账号写生产业务。

## 交付状态

统一预览：<https://oa.hzmaijie.com:4433/__preview/start?app=procurement-management>。进入“到货跟进”查看；确认后按既定流程正式发布（P1）。

本次未新增实现技术债务，无临时业务或权限妥协。扩展检查差异补充至既有 `PM-TEST-003`，优先级 P2；构建分包优化项保持原状态。正式发布仍需针对当时全部待发布修改重新冻结验证。
