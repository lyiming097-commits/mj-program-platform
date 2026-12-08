# 采购附件选择按钮样式统一

> **发布状态更新：2026-11-30 10:20:32（北京时间）已配套正式发布**，0120迁移及新后端能力已上线；下文“本次没有发布／后端尚未更新／待发布”指开发阶段。当前以[正式发布记录](deployment-all-pending-20261130-013807.md)为准。

日期：2026-11-30（北京时间）。本次只修改采购 App 前端，保留工作树其他修改；没有生产发布、数据库变更或生产业务写入。

统一前端预览：<https://oa.hzmaijie.com:4433/__preview/start?app=procurement-management>。沿用正式登录、预览授权、岗位、API 与审计；未登录访问返回登录提示，未放开权限。

## 实现

原先部分弹窗直接显示原生文件输入，部分用普通操作按钮选择文件，与应用模板的附件按钮不同。新增 App 内共用 `AttachmentUploadButton.vue`，对齐 `packages/platform-ui/src/PlatformAttachmentField.vue` 的浅蓝底、蓝色文字与上传图标、32px 高度、6px 圆角及 12px 字号。

20 个表单组件中的 21 处附件选择入口已使用同一外观，包括成品采购、备料预留、生产登记、催办、节点附件与归档，以及节点共用的辅费、发票、付款、个人垫付和供应商返还合同附件。兼容表单的同类入口一并调整。

各表单继续持有原生文件输入、校验指令、文件类型限制、事件及文件状态。外观组件通过插槽保留原输入，没有重新实现文件队列、上传接口、去重或重试逻辑。原生输入可通过点击或键盘打开选择器，禁用和字段错误分别显示相应外观。三个原先通过额外按钮触发文件输入的登记表单已移除不再使用的按钮和引用。

未使用整套 `PlatformAttachmentField` 接管文件列表，因为现有表单已有不同的列表、原件预览和失败续传状态；本次只适配选择入口外观，避免改动这些业务流程。销售任务单识别导入和紧凑聊天的专用工具栏不属于本次弹窗附件选择范围。

## 验证

证据位于 [evidence/attachment-upload-style-20261130](evidence/attachment-upload-style-20261130/)。浏览器写入使用隔离夹具，没有对生产上传文件或登记业务。

| 项目 | 结果 |
| --- | --- |
| 768、1024、1440px 实际浏览器对照 | 与共享模板实际按钮的高度、背景、文字、边框、圆角、字号、字重、间距及内边距一致；无页面横向溢出 |
| 每种宽度的交互检查 | 点击及空格打开原生选择器，多选、重复选择、禁用、成品采购文件回显和本地附件移除均通过 |
| 前端单元 | 449 项通过 |
| 节点结算浏览器 | 21 项通过，覆盖保存、附件失败续传、归档、权限及原地刷新 |
| 扩展采购下推浏览器 | 5 项中 2 项通过；3 项仍查找旧零部件批量下推或合同下推按钮，在去掉本次外观改动的隔离副本同样失败，不计入通过数 |
| 显式配置构建 | `python3 scripts/frontend-release.py build --app procurement-management --env-file server.env.docker --source-root .runtime/attachment-upload-style-20261130/source` 通过；保留既有大分块提示 |
| 差异检查 | `git diff --check -- apps/procurement-management` 通过 |
| 统一预览入口 | 未登录返回 401 与正常登录指引；本次未取得正式授权会话，不将隔离检查称为正式登录验收 |

截图：[768px](evidence/attachment-upload-style-20261130/attachment-upload-768.png)、[1024px](evidence/attachment-upload-style-20261130/attachment-upload-1024.png)、[1440px](evidence/attachment-upload-style-20261130/attachment-upload-1440.png)。逐宽度的样式及检查结果见 [verification.json](evidence/attachment-upload-style-20261130/verification.json)。测试和构建日志保存在同一证据目录。

## 交付状态与后续

本次功能及隔离验证已完成，无新增业务实现技术债务、权限豁免或上传流程妥协。旧流程测试夹具沿用 `PM-TEST-003`，P2，后续按现行预采购与合同办理流程维护；既有构建分块提示不在本次样式范围。正式授权会话的只读检查及正式发布待预览确认后按原流程办理。
