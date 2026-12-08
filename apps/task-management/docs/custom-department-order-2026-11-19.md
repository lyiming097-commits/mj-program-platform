# 自定义部门列表排序

2026-11-19 用户要求调整设置页左侧自定义部门列表的顺序。列表排序及下述应用部门统一弹出顺序已于北京时间 10:40:27 随 `department-order-20261119-v1` 正式发布，见 [发布与回退](department-order-release-2026-11-19.md)。下文保留开发验证记录。

## 操作与保存

- 默认只读，点击右上角“编辑”后，在左侧栏最底部固定显示“上移／下移”。部门列表单独滚动，按钮始终停留在底部，不遮挡列表。先选择部门，再调整顺序。
- 调整保留当前选中部门、配置草稿及成员显示，不立即写入；点击“保存设置”后统一保存。
- 取消或离开沿用未保存确认，确认放弃后恢复原顺序。保存失败仍保留草稿；保存中禁止继续排序。
- 搜索时只交换相邻匹配结果在完整列表中占据的位置，未匹配部门不挪位。选中部门被搜索隐藏、结果为空时两按钮禁用；首项不能上移、末项不能下移。
- 已停用部门同样可调整位置。排序不修改启用状态、主管、成员、来源和任务。

## 接口与范围

继续使用 `POST /settings/custom-departments` 提交有序 `items`，保留现有管理员权限、配置 revision 与组织 orgRevision 校验。后台既有 `materialize` 按数组位置写 `TaskDepartment.sort_order`，GET 返回配置中的顺序，无需新增接口、模型或迁移。这是共享部门配置的顺序；既有个人画布排序偏好仍由其原接口维护。

设置页排序操作修改 `CustomDepartmentSettings.vue` 及对应浏览器回归。控件复用已有按钮样式、主题变量和 Lucide 图标，采用原生按钮与有序列表。后续将此配置顺序应用到部门弹窗的范围见下文。

## 验证

- 2 条完整浏览器流程通过：原有设置／成员／停用／启用回归；新增顺序边界、选中项保持、搜索隐藏槽位、保存后重载、取消恢复、单匹配／无匹配、停用部门排序，以及 1440×960／1024×768 无页面横向溢出。
- 前端构建通过，产物 `/tmp/task-department-order-build-RrlPjv/` 仅用于验证。
- 测试使用模拟 API 与隔离浏览器，不向生产发送业务测试写入。日志 `/tmp/task-department-order-browser-20261119.log`、`/tmp/task-department-order-build-20261119.log`。
- 统一前端预览服务健康，自动读取当前工作区源码，不重启生产服务。
- 底部固定调整后再次通过上述两条浏览器流程和前端构建。额外用 50 个模拟部门检查溢出滚动，列表滚到底前后按钮区域坐标完全相同，始终位于左栏底部；截图 `/tmp/task-department-footer-check-Uog4jp/fixed-footer-1440.png`。日志 `/tmp/task-department-order-footer-browser-20261119.log`、`/tmp/task-department-order-footer-build-20261119.log`，验证构建 `/tmp/task-department-order-footer-build-4lVBmg/`。

## 应用部门弹出列表统一顺序

用户追加要求：任务系统凡弹出应用部门的地方均按上述配置顺序列出。

- 任务分配（节点、详情、标题 @、批量分配与转交）、发起／接收部门、公司／部门及自定义视图权限选择，都从排序后的应用部门目录构建候选。
- 部门任务池与交办提醒的视角选择器、部门显示设置采用相同目录序，不使用个人画布的根节点顺序。
- 任务池保持原来的来源大类顺序，部门来源内部及下方分组按配置排序，人员仍按原拼音规则排列。
- 当前部门只高亮、不置顶；搜索与权限过滤保留相对次序。已停用或目录缺失的历史分配值仅作为尾部当前值快照，原分配范围／自部门排除规则保留。
- 显隐操作继续按原始个人偏好数组保存，只改目标的 hidden，不把弹窗顺序写回个人画布。配置及目录数组均不原地修改。
- 设置内的系统部门是成员／授权来源，沿用系统目录；不使用应用部门配置替它排序。

统一排序函数位于 `frontend/src/taskDepartmentOrder.js`。排序本身无后端、模型、迁移或生产数据变更，现已随上述版本正式发布。

验证：4 项单元测试、7 条相关浏览器流程最终通过，包含公司／部门／个人来源分配、已选项不置顶、搜索、权限编辑、交办与池视角、来源分组、目录顺序变更、显隐保存保持个人排序。浏览器全程使用模拟接口。第一轮交办测试因夹具目录改为倒序而仍断言请求 ID 串顺序失败，修正为核对 ID 集合后通过；接口批量请求顺序不属于界面排序契约，生产代码未为此改写。

- 日志：`/tmp/task-department-popup-order-unit-20261119.log`、`/tmp/task-department-popup-order-browser-20261119.log`、`/tmp/task-department-popup-order-remaining-browser-20261119.log`、`/tmp/task-department-popup-order-pool-browser-20261119.log`。
- 构建通过：`/tmp/task-department-popup-order-build-20261119.log`，产物 `/tmp/task-department-popup-order-build-20261119/` 仅供验证；既有大包提示保留。
- 截图：`/tmp/task-department-popup-order-jrJApN/`、`/tmp/task-department-work-H2JtsW/`、`/tmp/task-company-permissions-zeAGKw/`。预览健康检查与 `git diff --check -- apps/task-management` 通过。
