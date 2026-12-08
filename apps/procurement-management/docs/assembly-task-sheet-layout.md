# 装配任务单界面布局

桌面编制及确认下发参照接单审批；单据预览、打印与 Excel 导出按根目录 `生产任务单.xlsx` 的“任务单装配组”工作表展示。采购任务详情与车间排单复用同一标准单据。编制、确认沿用 `BusinessDialog`，记录预览继续使用 `PlatformDetailDrawer`，手机页面保留原有布局与入口。

## 布局

- 弹窗最大宽度 980px，标题显示来源订单及草稿状态。
- 订单信息采用标签与控件同行：来源订单与制单日期同行，合同与订单编号同行；任务类型、生产用途保留各入口原有选择方式。
- 装配分工单独分区，小组、组长、编制人同行；768–900px 桌面按两列排列。
- 产品明细集中在表格，显示已选数量，勾选后在本行填写数量及纳期。车间入口另保留层次、到料时间、生产任务单号、明细及总体备注。
- 明细宽表仅在表格区域横向浏览，支持鼠标拖动、触控板和区域获得焦点后的左右键；编辑控件不拦截输入。
- 正文独立纵向滚动，错误和取消／保存按钮固定；提交中保留禁用与关闭保护。原有草稿保护、保存、预览和下发继续由各入口承载。

桌面字段及明细分别由 `AssemblyTaskSheetFields.vue`、`AssemblyTaskSheetLines.vue` 实现；`useAssemblySheetFields.js` 共用订单选项、人员搜索和产品选择操作。手机沿用 `AssemblySheetFields.vue`、`AssemblyPrototypeFields.vue` 模板，保留原日期、用途与可选字段处理。

## 预览与确认下发

- 预览外壳显示单据编号及草稿／已下发状态。单据正文使用样表 Logo、“生产任务单”标题、任务类型与生产用途选框、制单日期、装配车间组长、编制人、合同名称和订单编号。
- 明细严格使用样表的十一列：序、层次、货品编码、品名、型号、单位、订单数量、到料时间、生产任务单号、纳期、备注；最少保留四行，底部为“其他说明”。所有值来自已保存快照，空日期与可选内容留空，不带入样例数据或动态日期；历史用途“订单生产”按样表“发货生产”勾选展示，原业务值保留。
- 预览保留共享抽屉与列表上下文，桌面最大宽度 980px，窄桌面保留 28px 背景。标准单据整体支持拖动与键盘横向浏览，正文纵向滚动；导出、打印及确认下发固定在底栏，采购详情也提供真实 Excel 导出，失败可在抽屉内重试。
- 打印使用预览的同一转义模板，Logo 内嵌并等待解码和字体就绪后打印，采用 A4 横向。多页重复生产内容及列标题；表头基础信息保留在首页，以避免浏览器因完整首部过高而不重复列标题。Excel 继续复用后端净化模板，保留原始列宽、合并区域、Logo 和第 1–7 行打印标题。
- 确认下发使用相同订单及分工摘要，装配工艺、数量、标准工时和维护链接按表格对齐；领料复用生产下达的紧凑七列表格，分别显示需求、已预留、已分配及已选项数。确认栏和错误保持可见。
- 沿用原耗用归属选择、六位小数用量、零余量禁选、工艺单位不符拦截、版本与路线签名。未增加自动勾选或下发条件。下发失败保留草稿，预览在二级窗口打开时暂停操作，提交中禁止编辑与关闭。

`AssemblySheetSummary.vue` 与 `AssemblyDispatchFields.vue` 负责下发确认；`AssemblyTaskSheetPreview.vue` 通过 `domain/assembly-task-sheet-document.js` 渲染标准单据。`data/assembly-task-sheet-output.js` 负责打印及下载，两个入口复用；`assembly-task-sheet-print.css` 只负责单据版式，抽屉与下发确认仍使用桌面限定的 `assembly-document.css`。

## Excel 版式验收（2026-11-12）

- 后端生产单专项 10 项及 Django check 通过，检查十一列字段、用途兼容、四行序号、合并区域、日期、精确数量及 Excel 防公式处理。
- 标准单据与编制、预览、下发共 25 项前端专项通过，覆盖两个桌面入口、1440／1024／768px、390px 手机回归、滚动、打印窗口、Logo、弹窗拦截和特殊文本转义。
- 真实隔离 API 的装配及木工导出专项通过；采购任务详情实际下载 XLSX，检查到料时间、生产任务单号、明细备注、其他说明与 Logo，验证失败重试及预览／导出不写单据。
- 实际生成一页及五页 A4 横向 PDF，逐页检查列标题，确认 40 个产品与末尾说明完整保留。样张见 [standard-assembly-a4.pdf](evidence/assembly-task-sheet-layout/standard-assembly-a4.pdf)，长单见 [standard-assembly-multipage.pdf](evidence/assembly-task-sheet-layout/standard-assembly-multipage.pdf)；已人工查看首张与续页渲染图片。
- 生产任务单完整四项集成测试曾出现一项默认选单断言失败，该用例独立运行通过；本次装配导出专项独立通过。前端构建保留既有大包提示。验收使用自动清理的临时数据库、媒体与下载文件，未写入开发业务数据。

## 装配节点单据入口

已有装配任务单时隐藏“制作装配任务单”，保留单据查看及草稿编辑、下发。桌面将标题、单号、状态及操作合为紧凑一行，操作组不再显示通用工具栏的外框和留白；已有单据时不显示制作说明。长单号省略展示，悬停可查看完整编号；详情分栏宽度不超过 520px 时标题独立一行，多份历史单据逐行展示。

浏览器以内存数据验证 1440px、1024px、768px 桌面及 1400／740／510／350px 内容宽度：单份记录高度为 44px，窄分栏为 74px，无横向溢出；查看、编辑及下发窗口正常打开，多单据及无单据入口正常，前端构建通过。截图位于 `evidence/assembly-task-sheet-layout/entry-compact-*.png`。此组件由桌面任务执行详情使用，样式限定桌面媒体查询，手机保留现有详情入口。

## 验证（2026-11-12）

- 布局专项浏览器测试 10 项通过：两个桌面入口均检查 1440×900、1024×768、768×768，覆盖实际字段同行、控件边界、产品选择、六／十列表格横向浏览及完整保存参数。
- 覆盖订单切换清除原产品、必填校验、已分配产品禁选、长产品及 24 行正文滚轮、错误及底栏可见、提交中编辑与关闭保护，以及两个 390×844 手机入口的原表单、保存与关闭入口。
- 预览及下发专项 10 项通过：两个入口的 1440×900、1024×768；768×600 的长合同、20 行明细、实际滚轮、固定产品列、拖动与键盘横向浏览、固定错误及操作栏；两个 390×844 手机入口保留原布局。覆盖打印／导出事件、下发参数、已下发与只读权限、单位不符拦截、空工时与可选日期、以及截图中全部材料已分配的禁选场景。
- 车间真实隔离 API 浏览器回归 7 项通过，包括装配草稿保存、预览、打印、下发、分批报工，以及单据归属、编辑、未保存保护、刷新和浏览器历史。
- 前端构建通过，保留既有大包提示；App 差异空白检查通过。开发网关 `18081` 已能读取新组件，无需部署。

布局验收使用内存数据；真实接口验收使用自动清理的临时数据库及媒体目录，没有写入开发业务数据。布局截图保存在 [evidence/assembly-task-sheet-layout](evidence/assembly-task-sheet-layout/)，`task-*`、`workshop-*` 为编制，`preview-*` 为预览，`dispatch-*` 为确认下发；`dispatch-unavailable-1440.png` 对应全部材料已分配场景。已人工查看两个入口桌面及窄桌面的截图。

```sh
cd apps/procurement-management/frontend
node --test --test-concurrency=1 tests/assembly-task-sheet-layout.browser.test.mjs tests/assembly-preview-dispatch-layout.browser.test.mjs
PROCUREMENT_TEST_PYTHON=/home/silas/mj_program_platform/.local/venvs/procurement-management/bin/python PROCUREMENT_WORKSHOP_EVIDENCE=/tmp/procurement-assembly-layout-workshops node --test --test-concurrency=1 tests/workshop.integration.test.mjs
npm run build
```
