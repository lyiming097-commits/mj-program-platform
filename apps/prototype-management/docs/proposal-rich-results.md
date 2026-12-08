> 生产状态更新：2026-11-24 已随 `all-pending-20261124-022418` 发布，新增迁移已应用；下文为原开发交付说明。

# 富文本处理结果与附件

内部提议详情的“提交处理结果”已支持富文本、粘贴正文图片以及上传图片、视频和其他附件。复用本 App 的富文本和附件控件，上传接入全局附件任务；处理记录复用现有预览和下载，权限及回收站只读规则不变。手机保留原文本提交入口。

源服务新增 `ProposalRecord.body_html` 及附件关联，需配套源服务的 `proposals.0007_proposalrecord_attachments_proposalrecord_body_html` 迁移。内部 BFF 沿用原始 multipart 流式转发，无新增运行时接口或本地模型；增加富文本结果、文件及权限转发回归测试。

开发地址：`http://172.16.100.21:5197/prototype-management/`。本轮仅源码、开发迁移与隔离验收，未发布生产。

完整协议、大小限制、备份及后续发布说明见源工程 `/usr/local/mj_prototype_proposal/docs/提议与标注/提交与处理/富文本处理结果与附件.md`。临时浏览器脚本和截图为 `/tmp/proposal-result-ui.mjs`、`/tmp/proposal-result-ui/`。

验证：源服务隔离 PostgreSQL 111 项、BFF 隔离 PostgreSQL 18 项、临时 Playwright 12 组通过；两端类型检查、生产构建、Django 检查、迁移一致性和 OpenAPI 校验通过。浏览器覆盖两档桌面、校方手机原表单、失败保留、提交／未保存保护、409、图片和视频预览；业务 API 使用隔离模拟。详细日志、范围和限制见源工程文档。
