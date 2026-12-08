# 查询抽屉改动交接（2026-10-12）

## 当前状态与用户最新要求

用户说明这条需求发错窗口，要求停止继续修改，整理文档交给负责该需求的窗口。本轮已停止功能开发；收到停止指令后只做了只读状态核对和本交接文档编写，没有继续修改业务代码、重新部署或回退。

**停止前，任务系统前端已经执行了构建和容器更新。** 停止后的只读检查显示，新镜像对应的前端容器已运行且健康。因此本轮改动并非仅存在于本地源码。

接手者先确认真正的目标应用、查询对象和结果选择后的行为，再决定迁移、调整或回退这次误放到任务系统的实现。用户未指定真正目标应用，不能把本轮假设当作已确认需求。

## 原始需求与本轮采用的假设

原始需求：

> 再加一个搜索框查询，点击后也是抽屉弹出来，但是只有一个搜索框，然后输入后右边有查询按钮，点击查询，类似单选一样的，你参考下应用模板。

本轮曾询问查询对象是任务和标签、仅任务还是部门，没有收到具体回答。实现时说明并采用了以下假设：**在任务脑图新增独立“查询”入口，查询当前视图已授权的节点，单选结果后定位脑图。** 用户后来说明发错窗口，所以该业务落点未经确认。

没有实现企业查询、部门查询接口或跨所有视图查询；没有替换原来的 Ctrl+F 即时搜索。

## 本轮修改文件

路径均相对于 `/usr/local/mj_program_platform`。

| 文件 | 本轮操作 | 内容 |
| --- | --- | --- |
| `apps/task-management/frontend/src/components/TaskQueryDrawer.vue` | 新增 | 查询抽屉、搜索表单、提交查询、单选结果列表、键盘操作和样式 |
| `apps/task-management/frontend/src/components/TaskWorkspace.vue` | 局部修改 | 新增查询入口、开关状态、选中结果定位、视图切换清理及抽屉挂载 |
| `apps/task-management/frontend/src/components/MindMapCanvas.vue` | 局部修改 | 复用现有展开路径和定位动画，新增不依赖即时搜索状态的定位入口 |
| `apps/task-management/frontend/tests/node-query.browser.test.mjs` | 新增 | 使用隔离模拟数据检查提交查询、重复任务位置、展开定位、空结果、Esc 和焦点归还 |
| `apps/task-management/QUERY_DRAWER_HANDOFF_20261012.md` | 新增 | 本交接文档 |

未修改后端、数据库、迁移、共享组件源码、应用模板源码或其他应用。没有改动已有的任务删除功能。没有提交 Git commit。

**工作树原本有大量其他修改。上述两个现有 Vue 文件也已有大量其他批次改动，整份 `git diff` 不代表本轮修改，不能整文件回退。**

## 已实现的交互

1. 任务脑图工具栏原有“搜索”右侧新增“查询”按钮。
2. 点击后从整个页面右侧打开共享 `PlatformDetailDrawer`，标题为“查询节点”，默认宽度沿用平台抽屉。
3. 抽屉初始只有一个搜索输入框和右侧蓝色“查询”按钮，输入框自动聚焦；输入时不展示实时查询结果。
4. 点击查询或在输入框按 Enter 才提交；复用 `findMindMapSearchResults`，按当前已加载视图搜索名称、任务详情和人员等已有可搜索字段。
5. 提交后显示结果数量和列表；每行显示节点标题、祖先路径；同一任务的不同节点位置分别列出，以 `nodeId` 为键。
6. 采用应用模板单选的蓝色选中样式。查询后默认高亮并聚焦第一项；方向键、Home、End 可导航，点击或 Enter 选中。
7. 选中结果后关闭查询抽屉，选中脑图节点，展开必要祖先并动画定位；不主动打开任务详情。
8. 支持查询收起的节点，空结果显示“没有匹配的节点”。排除时序视图单独的周结构查询结果，沿用现有即时搜索的处理方式。
9. 关闭按钮、Esc、完整遮罩点击及焦点归还由共享抽屉处理；没有重新实现遮罩。
10. 切换视图、部门范围或内容页会关闭查询抽屉。查询打开时阻止原即时搜索再次打开，并禁用业务撤销。
11. 加载中、投影尚未对应当前视图、详情已打开或相关编辑状态不允许时，查询入口禁用。

## 两个现有文件的精确改动边界

行号为交接时源码位置，后续编辑可能偏移；优先用符号名定位。

### `TaskWorkspace.vue`

- 约第 58 行：新增 `TaskQueryDrawer` import。
- 约第 359 行：新增 `const nodeQueryOpen = ref(false)`。
- `openMindMapSearch()` 约第 4002 行：增加 `if (nodeQueryOpen.value) return`。
- 约第 4022 行：新增 `openNodeQuery()`，关闭现有搜索/更多设置/节点菜单，再打开查询抽屉。
- 约第 4029 行：新增 `selectNodeQueryResult(result)`，查找节点、关闭查询抽屉、调用 `selectTreeNode` 并执行定位。
- 约第 4039 行：新增监听 `[activeView, departmentViewId, contentTab, settingsTab]`，关闭查询抽屉。
- `locateMindMapSearchResult()` 约第 4146 行：原本无参数并在函数体中读取当前即时搜索结果；现在支持显式 `result` 参数及 `{ querySelection = false }`，默认行为仍读取当前即时搜索结果。
- 同函数约第 4175 行：查询选择时调用 `canvas.locateNode(...)`，普通即时搜索仍调用 `canvas.locateSearchResult(...)`；时序月份/日期切换沿用原逻辑。
- `canUndoLastAction` 约第 5286 行：新增 `&& !nodeQueryOpen.value`。
- 模板约第 11422 行：新增按钮，稳定标识 `data-ai-action="task.query.open"`，置于原搜索与撤销按钮之间。
- 模板约第 12063 行：在原任务详情抽屉前挂载 `TaskQueryDrawer`，传入 `treeRoot`、`tasksById`、加载状态，绑定关闭/选择事件。

### `MindMapCanvas.vue`

- 约第 2228 行，将：

  ```js
  async function locateSearchResult(nodeId, ancestorIds = [])
  ```

  改为：

  ```js
  async function locateSearchResult(nodeId, ancestorIds = [], requireSearchMatch = true)
  ```

- 函数中原来的两项搜索状态校验：

  ```js
  || !props.searchActive
  || props.searchCurrentId !== nodeId
  ```

  改为：

  ```js
  || (requireSearchMatch && (!props.searchActive || props.searchCurrentId !== nodeId))
  ```

- `defineExpose` 约第 2270 行新增：

  ```js
  locateNode: (nodeId, ancestorIds) => locateSearchResult(nodeId, ancestorIds, false),
  ```

原路径展开、异步请求序号保护及居中动画未重写。

## 验证结果

已执行：

```bash
npm --prefix apps/task-management/frontend run build
node --test apps/task-management/frontend/tests/node-query.browser.test.mjs
```

- 本地前端构建通过；后续最终源码也经过 Docker 镜像内构建并通过。
- 新增浏览器测试最终通过：1 个测试，使用 Mock API，没有修改生产数据。
- 测试覆盖查询前不出结果、任务详情文本匹配、同一任务两个位置分别返回、单选并展开正确分支、空结果、Esc 关闭和焦点归还。
- 测试第一次失败是断言错误地预期 `is-selected`，实际任务卡片类名是 `selected`；修正测试断言后通过，没有为测试修改原卡片样式。
- 检视了查询结果截图，未跑完整系统回归。
- 未完成通过实际登录账号的线上交互验收，也未执行最终网关页面 HTTP 可访问性检查；用户已要求停止，不继续补测。
- 未专项验证双屏查询、所有时序日期导航、权限实时变化及大规模结果列表。

截图仅在当前主机临时目录：

- `/tmp/task-node-query-results.png`：有查询结果的抽屉。
- `/tmp/task-node-query-drawer.png`：无匹配结果的抽屉。

## 部署状态

停止前已执行：

```bash
docker compose --env-file server.env.docker -f compose.yaml -f .runtime/compose.apps.yaml build task-management-frontend
docker compose --env-file server.env.docker -f compose.yaml -f .runtime/compose.apps.yaml up -d --no-deps --no-build task-management-frontend
```

仅更新任务系统前端服务；没有运行后端部署或数据库迁移命令。

停止后只读检查结果：

```text
container: mj_task_management_frontend
image: sha256:c1e248f0a5cbe29ff349aac0b77e207455e7f5bb19fa10c8c52b671a987326cc
status: running
health: healthy
started: 2026-10-12T09:25:05.377693961Z
```

镜像内最后一次构建生成的入口资源：

```text
dist/assets/index-CAy-Ubw1.css
dist/assets/index-CrJI-uox.js
```

## 接手提醒

- 当前实现是基于错误窗口上下文的“脑图节点查询”，不能直接当作真正目标模块已完成。
- 如果迁移到其他应用，可参考抽屉的表单和单选交互，但应使用目标应用自己的数据与查询权限。
- 如需撤销任务系统本轮改动，只撤销上文列出的局部代码和两个新文件；保留所有原有改动。源码回退后还需另行更新前端部署，线上容器不会随源码自动变化。
- 本轮收到停止指令后没有执行回退，也没有替用户决定保留还是删除。
