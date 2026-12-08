# 采购合同编辑表单

桌面端普通采购与委外合同使用紧凑分组表单，继续复用现有业务弹窗、字段、搜索选择器及表格组件。合同入口已改为直接打开本表单，状态、授权和返回规则见[合同统一窗口](contract-window.md)。

- 采购来源集中展示用途、货品类别、关联任务和物料同步；任务选项显示业务编号与名称。
- 基本信息按字段长度分配宽度，合同编号和地址使用较宽区域，日期和联系人使用较窄区域。
- 物料采用表格编辑，集中展示货品与编码、规格、单位、数量、含税单价、金额和交货日期。展示全部合同物料，保留当前明细编辑方式，其他行只读且保存时保留。
- 基本信息与物料默认展开，条款和签章默认折叠；校验失败时自动展开对应分组，并在忙碌控件完成焦点恢复后聚焦错误字段。
- 底栏左侧放自动保存状态及合同版本，右侧依次放关闭、预览合同、PDF 导出与流程操作。桌面不再提供“保存合同草稿”“保存并生成合同”按钮；手机保留原操作栏。
- 本行金额兼容后端六位小数数量与四位小数单价，使用整数精度计算后只舍入一次到分；与整份合同金额区分。

样式限定在桌面合同编辑弹窗中。手机继续使用原有纵向字段、全部展开分组和原操作栏。宽表仅在自身区域横向滚动，保留拖拽、触控板和键盘浏览。

## 验证

```bash
PROCUREMENT_TEST_PYTHON="$PWD/.local/venvs/procurement-management/bin/python" node --test apps/procurement-management/frontend/tests/contract-editor.integration.test.mjs apps/procurement-management/frontend/tests/contract-context.integration.test.mjs
PROCUREMENT_TEST_PYTHON="$PWD/.local/venvs/procurement-management/bin/python" node --test --test-name-pattern '浏览器合同生成' apps/procurement-management/frontend/tests/server.integration.test.mjs
npm --prefix apps/procurement-management/frontend test
npm --prefix apps/procurement-management/frontend run build
```

编辑器浏览器检查覆盖普通与委外合同、真实保存与生成、多行明细保留、预览不写入版本、PDF 导出、失败后草稿保留，以及 1440×900、1024×768、390×844 布局。上下文回归覆盖父任务、备料草稿、关闭、Esc 及浏览器历史。测试使用临时数据库与独立浏览器上下文，结束自动清理验收数据。

截图输出至 `/tmp/procurement-contract-editor-{1440,1024,390}.png` 与 `/tmp/procurement-contract-editor-outsourcing.png`。

2026-11-05：编辑器 3 项、合同上下文 5 项及新建合同 1 项浏览器检查通过，截图已人工核对；前端构建通过，仍有既有包体积提示。单元测试 211/212 通过，剩余失败为既有 `ReservationCancellationDialog.vue:6` 禁用原因提示检查，本次未修改该文件。未部署。
