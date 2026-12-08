# 接单审批弹窗布局验收

日期：2026-11-04。

## 实施范围

宽度 ≥768px 的接单审批及只读审批记录使用紧凑布局，最大宽度仍为 980px。该次改动仅限审批，手机端及其他业务弹窗保留原布局。接收表单后续复用此紧凑布局，见[接收表单布局验收](product-receipts-acceptance.md#接收表单布局优化2026-11-04)。相关改动只涉及采购前端，无 API、数据模型、数据库迁移或部署操作。

- `BusinessDialog` 增加可选 `title-extra` 插槽。审批状态和简短说明放在标题旁，原 `h2` ID 和对话框可访问名称保持有效。
- 基础信息保留任务来源、项目、要求交期和制单人，任务单预览入口在右侧。
- 产品明细保留五列，产品／规格占 24%／20%，数量／交期宽 90px／110px，其余分配给产品要求。正文区块间距 12px、单元格上下留白 8px，数量右对齐，长文本完整换行。
- 采购分工使用五列 Grid，按系列展示产品、负责人、匹配状态及调整入口。资料问题在所属行下方，人员选择器在当前行展开，继续使用共享搜索选择器及原有系列分配校验。
- 后续负责人前移改动将“整单采购负责人”置于桌面采购分工标题右侧，沿用共享选择器的 `control` 尺寸；审批意见标签与输入框横向排列，保留三行输入高度及首屏完整可见。手机使用原有纵向表单。
- 固定摘要直接使用已有去重校验结果的数量；无问题或只读时隐藏。有错误时，服务端错误带固定在摘要与按钮之间。
- 正文是唯一纵向滚动区。产品表头相对正文吸顶，在产品表离开视口后自然退出；采购分工后紧接审批意见，审批历史默认折叠。表头偏移包含正文 Grid 的顶部留白，避免露出表头背后的内容。

## 验收结果

标准销售任务单包含三行产品、两个系列。在 1440×900 下，无需滚动即可看到完整分工区和审批意见框。1440×900、1024×768、768×1024、390×844 均无页面或弹窗横向溢出，底部操作按钮未裁切。

长内容样例通过真实上传接口创建，包含 18 行产品、长规格、长定制要求、两个真实系列及一个缺系列分组。验证全文保留、单一正文滚动、表头吸顶、表头退出、行内人员选择和菜单边界；在正文顶部、中部和底部检查固定摘要与操作按钮。

审批回归覆盖：资料缺失阻断通过但允许退回、调整系列全部产品的负责人、普通查看者只读、系统白名单审批、已审批记录、通过后接收、退回修改并重提、版本冲突保留草稿、未保存确认，以及来源任务单预览的返回／关闭／Esc／遮罩、置顶层级、焦点和草稿／滚动位置恢复。详情仅保留一个底部审批入口，点击节点不打开审批弹窗。

## 自动化检查

- 前端构建通过；现有大文件分块提示仍在，不影响构建结果。
- 审批领域测试 3 项通过。
- 入口、审批及布局浏览器集成测试共 10 项通过。
- 当前改动的 `git diff --check` 通过。

并行合并回归中曾有一项在页面初始化阶段超时；随后独立复跑入口套件，4 项全部通过。该超时发生在审批交互开始前，未修改测试断言或增加等待时长。复现命令按文件顺序运行，避免同时启动多套浏览器验收环境。

复现命令（仓库根目录执行）：

```bash
npm --prefix apps/procurement-management/frontend run build
node --test apps/procurement-management/frontend/tests/intake.test.js
PROCUREMENT_TEST_PYTHON="$PWD/.local/venvs/procurement-management/bin/python" \
  node --test --test-concurrency=1 \
  apps/procurement-management/frontend/tests/intake-alignment.integration.test.mjs \
  apps/procurement-management/frontend/tests/intake-entry.integration.test.mjs \
  apps/procurement-management/frontend/tests/intake-layout.integration.test.mjs
```

浏览器验收使用 `realApiEnvironment` 启动临时 SQLite、媒体目录、Auth 测试快照和独立 Vite；测试结束自动关闭并删除临时数据，不写开发数据库。此处是前端布局及交互验收，不替代生产 PostgreSQL 或真实 Auth 联调。

## 截图

| 场景 | 证据 |
| --- | --- |
| 桌面首屏，三行产品与两个系列 | [1440×900](evidence/intake-layout/approval-1440.png) |
| 窄桌面 | [1024×768](evidence/intake-layout/approval-1024.png) |
| 桌面断点 | [768×1024](evidence/intake-layout/approval-768.png) |
| 手机原布局回归 | [390×844](evidence/intake-layout/approval-390.png) |
| 只读审批记录 | [只读记录](evidence/intake-layout/record-1440.png) |
| 长内容、吸顶表头及固定摘要 | [长产品表](evidence/intake-layout/long-products-1440.png) |
| 行内人员选择及菜单边界 | [人员选择](evidence/intake-layout/assignment-picker-1440.png) |
| 滚动顶部时的固定错误带 | [固定错误](evidence/intake-layout/fixed-errors-1440.png) |
| 行级问题、分工与意见框 | [分工及问题](evidence/intake-layout/assignments-errors-1440.png) |
| 展开历史后，产品表及表头退出视口 | [表头退出](evidence/intake-layout/history-table-exit-1440.png) |
