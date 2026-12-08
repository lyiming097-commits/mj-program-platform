# 单笔原始票据上传区置顶（2026-11-16）

## 状态

已于 2026-11-16 17:43:14（北京时间）正式发布，正式入口 `/maijie-expense/release-20261116-invoice-upload/`。见 [正式发布记录](invoice-upload-top-release-20261116.md)。统一预览继续保留：<https://oa.hzmaijie.com:4433/__preview/start?app=maijie-expense>。

以下为开发阶段记录：前端先进入统一预览，随后用户授权正式发布。未修改后端或生产单据，预览及正式页面沿用原登录、API 和业务权限。

## 行为

- 桌面费用明细中，将原始票据区移到“发票信息”标题下、开票日期等字段上方；“从本地上传”和“识别发票”与选中上传区并排，窄抽屉自动换行。
- 点击或 Tab 聚焦上传区后显示蓝色选中状态，支持 Ctrl+V／⌘V 粘贴 PNG、JPEG 图片；也可拖入 PDF、OFD、JPG、PNG，或使用本地文件选择器。纯文字和不支持的格式给出提示。
- 粘贴事件只绑定当前上传按钮；费用说明等输入框仍正常粘贴文字，图片不会上传到失焦区域。Escape 先取消上传区选中状态。
- 文件先进入本笔原始票据列表，用户点击“识别发票”后使用已有 OCR 流程。追加票据自动选中该批第一张可识别票据，也可手动切换。识别中禁用上传和移除。
- 原始票据只显示一处，保留缩略图、预览、下载及移除确认；补充附件留在下方。审批只读页面使用相同票据位置，继续禁止编辑和上传。手机原位置及上传方式保持原状。

## 验证

- `npm run build` 和 156 项前端测试通过；构建仍有既有大包提示。
- 新增 `frontend/scripts/item-upload.browser.mjs`，1440、1024、768、390 宽度通过。桌面使用真实浏览器剪贴板及 Ctrl+V，验证置顶位置、本地选择、拖入文件、自动选择新票据并识别、忙碌保护、正常文字粘贴、Escape、取消移除和窄抽屉无溢出；手机验证原文件输入和字段可编辑行为。
- `item-sections.browser.mjs` 的 1440、1024、390 场景通过，覆盖税率计算、服务端／本地票据识别、失败及重复发票保护、手工费用信息保留和保存载荷。
- `approval-item-detail.browser.mjs` 的 1440、1024、768、390 场景通过，覆盖审批行点击、只读金额、嵌套附件预览、独立操作及焦点。
- 共 11 个浏览器尺寸场景，所有业务 API 均模拟，未提交测试票据至生产。桌面和窄抽屉截图已人工核对。
- 统一预览 Vite（22008）已返回包含本次组件变更的源码；公共预览入口匿名访问仍返回 401。

日志：`/tmp/expense-upload-top-{build,unit,approval,sections}.log`、`/tmp/expense-item-upload-browser.log`。

截图：`/tmp/expense-item-upload-20261116/`、`/tmp/expense-upload-top-approval/`、`/tmp/expense-upload-top-sections/`。

修改前源码备份：`backups/apps/maijie-expense/invoice-upload-top-preview-20261116-093322/`。写入前已确认 `/dev/sda` XFS，UUID `b6a8a116-d267-4755-b300-758729d7750b`。
