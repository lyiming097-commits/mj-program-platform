# 部门费用显示申报人部门（2026-11-16，统一预览）

同日后续按用户要求，部门名称和项目名称均已合并进「费用归属」单个控件，当前行为见 [费用归属合并记录](combined-attribution-preview-20261116.md)。下文保留初次实现与验证记录。

按用户标注图，桌面费用明细选择「部门费用」后，在费用归属旁显示「部门名称」，自动带入申报人的所在部门，禁用下拉修改。提示为「根据申报人所在部门自动填写，不可修改」。未分配部门时显示明确空状态。窄抽屉随既有字段网格换行；手机沿用原表单。

部门来源为报销申请已有的 `form.department`：新申请由当前申报人的组织目录信息初始化，已有单据沿用保存的所在部门。通过 `ExpenseItemDrawer`、`ExpenseLineItem` 传入 `ExpenseAttributionFields`；不使用费用承担部门，也不新增可编辑的明细部门副本。归属与部门沿用现有保存接口，本次无需配套后端或数据库迁移。

选择「项目费用」仍显示原 CRM 项目选择器；选择「售后费用」隐藏部门和项目字段，原项目清空规则保持一致。部门选择器复用 `ExpenseSelect` 的真实禁用状态，鼠标及键盘均不能打开菜单；仅在本字段覆盖禁用透明度，保证部门文字可读。

验证：Vite 构建、10 项申请组件回归通过。隔离浏览器检查 1440、1024、390 和未分配部门四个场景，覆盖自动带入、鼠标／键盘锁定、与承担部门区分、三种归属切换、清除旧项目、保存请求、保存重开保留部门快照、窄抽屉无溢出及手机不新增入口。全部 API 使用模拟数据，未写生产单据。

日志：`/tmp/expense-department-{build,unit,browser}.log`。临时浏览器验证脚本：`/tmp/expense-department.browser.mjs`。截图：`/tmp/expense-department-20261116/`。

修改前备份：`backups/apps/maijie-expense/department-attribution-preview-20261116-065217/`，写入前已核对 `/dev/sda` XFS 和 UUID。保留此前预览及其他工作树修改。

已确认统一预览（22008）返回当前字段实现，未正式发布。入口：<https://oa.hzmaijie.com:4433/__preview/start?app=maijie-expense>。
