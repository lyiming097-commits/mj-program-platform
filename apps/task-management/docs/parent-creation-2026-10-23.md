# 父级新增菜单（2026-10-23）

## 本轮范围

- 新增标签、新增任务各自提供「子级／同级／父级」，父级紧跟同级；移除独立的新建父标签菜单项。
- 点击两行标题仍默认新增子级。单选可包入新父节点；同父级多选可整体包入新父标签或父任务。多选时不开放子级、同级和行标题。
- 保留选中节点身份、相对顺序、未选中同级相对顺序及原下级；新父节点占据最靠前的选中位置。
- 固定根、部门节点、自动交办入口及跨父级选择维持原限制，不新增权限。过去日期仍不能创建任务。
- 使用现有弹窗、焦点、键盘、遮罩完整点击、未保存保护和保存失败处理，不更改其他交互。

## 后端与数据边界

普通树 `/tree-nodes/group` 和个人工作 `todo-timeline/nodes/actions` 的 `group` 接收 `displayType=label|task`，省略保持旧父标签行为。在一次事务内创建父节点并重新挂接，版本、权限、树归属、循环和深度校验失败全部回滚；不采用前端先创建再逐个移动。

新父任务按目标树创建规则初始化：普通树开始日期为今天，个人工作为所选日期；预计完成日期为空、无需确认、进行中（未来开始仍由前端派生待开始）。公司和部门树负责人为空，个人／自定义视图为当前用户；个人发起人仅固定个人工作默认本人。不继承下级任务的详情、人员、日期、状态等字段。保存唯一任务本体与来源、负责人关联和创建记录。

个人工作修改共享整理树，不恢复旧的每日独立快照。完整「我的任务」传入 `fullTree`，避免完整树中不属于当天的节点被误拒绝。任务与原下级内容不变。普通树沿用一步撤销，个人工作结构仍无撤销。

没有模型变化、没有新迁移，不批量修改历史任务或用户权限。

## 验证

- 52 项后端专项在 SQLite 和隔离 PostgreSQL 分别通过，覆盖新父任务默认值、来源、本体、排序、下级保留、撤销、权限拒绝、版本冲突及失败回滚。
- 测试类：`test_parent_creation.ParentCreationTests`、`test_parent_creation.TimelineParentCreationTests`、`test_selection_actions.SelectionActionTests`、`test_todo_node_actions.TodoNodeActionsTests`。
- `makemigrations --check --dry-run` 无模型差异；前端构建成功，仅已有大 chunk 提示。
- `selection-actions.browser.test.mjs` 普通树和个人工作两场景已通过源码及候选构建产物验证：两行菜单顺序、无溢出、多选父标签、单选父任务、键盘操作、原下级保留。补充的子级／同级空草稿取消和多选父任务也在候选及已发布原入口通过。
- 未跑全系统完整回归。旧 `custom-view-quick-create.browser.test.mjs` 的版本冲突重试用例仍等待旧式只读编辑框而超时；在本轮修改前线上对应源码同样复现（第 410 行），不作为本轮父级功能的通过项，也未扩大范围修改其业务逻辑。
- 浏览器全量拦截 `/api/**` 使用隔离数据，不向生产创建测试任务。

## 发布准备

隔离目录：`.local/deployments/task-parent-create-20261023-ZqKKEu`。以前一版线上源码／镜像为基线，只覆盖本轮前端 3 个业务文件及后端 3 个业务文件，保留其他未发布工作。

- 前端候选：`mj_program/task-management-frontend:parent-create-20261023-zqkkeu`。
- 后端／worker 候选：`mj_program/task-management-backend:parent-create-20261023-zqkkeu`。
- 发布前校验线上基线、源码一致性、已有迁移状态，并备份及验证本应用 PostgreSQL 归档。
- 仅更新任务系统后端、worker、前端；数据库容器、Auth、Portal、共享组件及任务系统 2.0 不动。失败恢复旧应用镜像，不倒退业务数据。

## 发布结果

2026-10-23 17:55（Asia/Shanghai）部署完成：

- 原入口 `https://oa.hzmaijie.com:4433/task-management/workspace/` 与本机网关均返回新前端资源 `index-DgI5-VTn.js`、`index-xG6Fm9p5.css`，未更换应用链接。
- 前端镜像 SHA：`1952c91f5359c7f945529f3c65d5da9f9e7465220c99357c9980aeba6ebb6ba8`。
- 后端／worker 镜像 SHA：`6ca5ac6f89710c594dbaef134a0afe1949e489518af41b461b92662620c381e4`。
- 三个应用服务均 healthy，内外 ready 接口通过；启动日志为无待执行迁移，`manage.py check` 通过。线上后端三份业务补丁哈希与本轮源码一致。
- 数据库容器 ID、镜像及启动时间上线前后完全一致，没有重启或恢复生产数据库；发布前归档已通过 `pg_restore --list` 验证，保存在隔离目录的 `task-management-predeploy.dump`，权限为 0600。
- 已发布原入口使用 mock API 再跑上述两个浏览器场景均通过，没有真实业务测试写入。截图：`/tmp/task-selection-actions-XYX3wU/ordinary-parent-menu.png`、`/tmp/task-selection-actions-p1H5yG/dated-parent-menu.png`。
- 隔离目录保存 `deploy.log`、`deployed.txt`、`browser-candidate.log`、`browser-deployed.log`、`backend-sqlite.log`、`backend-postgres.log` 与数据库前后状态、备份校验文件。后端两类数据库测试均以本轮镜像执行；宿主旧虚拟环境缺少 Django，未安装或变更宿主依赖。
- 回滚镜像保留为前后端各自的 `rollback-parent-create-20261023-zqkkeu` 标签；只回滚应用镜像，不覆盖用户后续数据。

已完成本轮专项验证，未宣称全系统完整回归通过；旧版本冲突重试用例的已知超时仍保留记录。
