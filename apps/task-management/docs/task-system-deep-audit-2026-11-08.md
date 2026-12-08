# 任务管理系统深度检查报告（2026-11-08）

后续用户要求“直接修复”，本报告所列问题的修复及完整回归结果见 [审计修复记录](task-system-audit-fixes-2026-11-08.md)。以下保留修复前的审计证据，不代表修复后的测试结果。

检查对象为当前正式发布版本。本轮仅检查，未修复业务代码、未部署，也未向生产数据库写入测试任务或脑图。

结论：复现了 **3 类运行时缺陷、2 类测试体系问题**；另发现 **3 处明确的性能风险**。以下分别列出，不把旧测试失败直接当作线上功能故障。

## 1. 检查范围与依据

- 前端镜像：`mj_program/task-management-frontend:text-mindmaps-tabs-20261108-v1`。
- 后端镜像：`mj_program/task-management-backend:text-mindmaps-sides-20261108-v1`。
- 跨日 worker：`mj_program/task-management-backend:text-mindmaps-20261108-v1`；本次相关跨日逻辑与受测后端一致。
- 冻结源码：`backups/apps/task-management/text-mindmaps-tabs-20261108-YjgU7C/build-context/`。
- 浏览器整套用例使用该冻结源码；针对疑点的复测还使用了本次发布的 `release-dist` 静态资源。
- 数据库写入测试使用断开外网的临时 PostgreSQL；跨日故障隔离另用临时 SQLite。浏览器业务接口使用模拟响应。生产侧只读检查容器、迁移、健康状态和现有日志。
- 已遍历任务应用 URL 表中的全部 **57 条路由**，含健康接口、工作区尾斜杠别名、已停用兼容接口。不能把路由数量等同于所有分支覆盖率。

## 2. 已复现的运行时缺陷

### F1｜优先：一个用户跨日处理失败，会中断本轮后续用户

**触发条件：** 后台跨日服务遍历用户，其中一个用户的 `ensure_current` 抛出异常。

**实际行为：** 异常捕获包在整个用户循环外面，直接退出本轮循环；后面的用户不会被处理。30 秒后重新遍历，如果前面的错误持续发生，后续用户仍可能被挡住。

**用户影响：** 后续用户的未完成事项可能没有被后台按时顺延。打开自己的工作区仍可单独触发补齐，因此不能将此问题描述为所有任务永久丢失。

**复现证据：** 在隔离数据库放两个待处理用户，对第一个用户注入异常，实际执行管理命令，结果为：

```json
{"workerOwnersCalled":["audit-broken-owner"],"healthyOwnerSkipped":true}
```

这是故障注入验证；未证明生产当前已有某个用户持续报错。

**位置：** [rollover_todo_timeline.py](/usr/local/mj_program_platform/apps/task-management/backend/task_management_api/management/commands/rollover_todo_timeline.py:27)。

**建议：** 每个用户独立捕获异常，继续其他用户；日志明确失败用户和处理日期；区分“进程存活”与“本轮部分业务失败”。

### F2｜中优先：深层 JSON 没有受控拒绝，抛出未捕获异常

**触发条件：** 已登录请求提交约 1,200 层嵌套的 JSON。复现请求体只有约 2.4 KB，不需要大文件。

**实际行为：** `json.loads` 抛出 `RecursionError`，公共请求体解析只捕获 JSON 格式和编码错误，没有捕获深度错误。正常 Django 请求链会形成 500，无法给用户明确的参数错误提示。

**覆盖结果：** 在 **33 个路径、41 个方法/路径组合**中复现。涉及任务写入、流程、移动/复制、日期节点、权限设置、文本脑图等共享解析逻辑。全部未登录业务探测仍被 401 拒绝，没有因此绕过认证。

**位置：**

- [task_views.py](/usr/local/mj_program_platform/apps/task-management/backend/task_management_api/task_views.py:222)
- [views.py](/usr/local/mj_program_platform/apps/task-management/backend/task_management_api/views.py:53)
- [text_mindmaps.py](/usr/local/mj_program_platform/apps/task-management/backend/task_management_api/text_mindmaps.py:110)

**建议：** 统一有大小和深度边界的解析入口，将深度异常返回明确的 400/413。不要靠提高 Python 递归上限掩盖问题。现有节点层级校验在 JSON 解析之后，不能替代此校验。

### F3｜中优先：部分文本字段接受 NUL 字符，保存到 PostgreSQL 时失败

**触发条件与实测：**

| 输入位置 | 结果 |
| --- | --- |
| 新建任务标题 `content` 含 `\u0000` | 数据库 `DataError` |
| 修改任务标题含该字符 | 同上 |
| 新建或修改任务详情 `detailHtml` 含该字符 | 同上 |
| 文本脑图名称 `title` 含该字符 | 同上 |
| 文本脑图节点 ID、根节点 ID 含该字符 | PostgreSQL JSON 字段报不支持该 Unicode 转义 |

共复现 **7 个异常输入场景**。文本脑图的节点正文已有 NUL 校验，但名称和节点编号没有统一校验。

**用户影响：** 特殊粘贴文本或异常客户端输入会造成持续保存失败；重复提交相同内容无法解决。事务可以回滚，当前证据不支持“保存了一半”或数据已经丢失的结论。

**位置：**

- [task_views.py](/usr/local/mj_program_platform/apps/task-management/backend/task_management_api/task_views.py:230)
- [rich_text.py](/usr/local/mj_program_platform/apps/task-management/backend/task_management_api/rich_text.py:154)
- [text_mindmaps.py](/usr/local/mj_program_platform/apps/task-management/backend/task_management_api/text_mindmaps.py:42)（节点编号）及同文件第 126 行（名称）。

**建议：** 对所有进入数据库的字符串采用一致校验，NUL 返回可理解的 400；继续允许普通 Unicode、中文与表情。使用 PostgreSQL 做回归，SQLite 不足以验证这一类问题。

## 3. 测试体系中的问题

### T1｜迁移测试没有恢复最新结构，导致后续 3 个并发用例报错

完整后端套件实际结果是 **801 项：798 通过、3 报错**，不能写成“全套通过”。

失败项：

1. 文本脑图并发编辑不互相覆盖。
2. 文本脑图两个并发首次保存和重试只提交一次。
3. 相同树操作并发只提交一次。

原因已定位到 [test_task_labels.py](/usr/local/mj_program_platform/apps/task-management/backend/task_management_api/test_task_labels.py:88)：测试先退回迁移 0067，最终只恢复到 0068，没有恢复运行前的最新迁移。之后的测试缺少文本脑图和树操作回执表。后续其他迁移测试会沿用已经受污染的起始结构。

**验证：** 这 3 项在全新 PostgreSQL 测试库上独立重跑全部通过。生产只读检查确认 0066～0071 均已应用，不能把这次测试报错误报为线上漏迁移。

**建议：** 使用统一迁移测试基类，在最终清理中恢复进入测试前的叶子迁移；恢复动作必须在断言失败时也执行。修复后再完整跑一次，验证顺序污染真正消除。

### T2｜浏览器套件积累了旧规则和不稳定等待，已不能直接当发布门槛

68 份浏览器测试文件均执行。首轮 **48 通过、20 未通过**。排查测试环境、异步等待和旧数据夹具后，另有 5 份复测通过，合计 **53 份通过、15 份未完整通过**。

这不是 15 个已证实的线上缺陷。残留用例的失败点详见第 6 节；其中一些在真正要验证的操作之前就停住了，因此其后续断言没有完成覆盖。

具体的问题是 [custom-view-quick-create.browser.test.mjs](/usr/local/mj_program_platform/apps/task-management/frontend/tests/custom-view-quick-create.browser.test.mjs:396)：用例等待新版连续新增流程不再保证出现的只读编辑框；失败后没有释放它自己设置的刷新等待开关，后续子用例级联超时，最终被 180 秒审计超时终止。

**建议：** 以当前每日独立安排、主树和权限规则更新夹具；删除失效的页面结构假设；等待真实可见状态；用 `finally` 释放模拟请求开关。保持历史业务断言，但不要继续要求已经取消的 UI。

## 4. 性能风险（代码路径确认，未做线上耗时压测）

| 风险 | 当前代码行为 | 可能影响与建议 |
| --- | --- | --- |
| 单个任务转标签读取、锁定全量日期版本 | [task_label_conversion.py:81](/usr/local/mj_program_platform/apps/task-management/backend/task_management_api/task_label_conversion.py:81) 先锁所有未归档版本，再收集这些版本的任务并加载内容，第 97 行才排除无关版本 | 成本随全系统用户和历史数据增长；缩小到实际包含该任务或其位置的版本，避免读取无关任务及其预取关系 |
| 重启任务扫描所有用户的日期 JSON | [daily_arrangements.py:238](/usr/local/mj_program_platform/apps/task-management/backend/task_management_api/daily_arrangements.py:238) 遍历所有已启用用户的未归档日期版本，逐个查一个 task ID | 一次重启的成本取决于全系统历史量；建立任务到位置的可查询索引，或先在数据库筛出相关版本 |
| 长时间未推进的用户补日时长事务持有共享锁 | [daily_arrangements.py:346](/usr/local/mj_program_platform/apps/task-management/backend/task_management_api/daily_arrangements.py:346) 锁工作区，再逐日读取和写入，完成全部欠账后提交 | 存在未完成任务且欠多天时，可能拖慢其他需要同一锁的操作；考虑按用户和有界批次补齐，保留幂等及事务一致性 |

第三处已经对“没有待顺延任务”的日期做了跳过，不能描述为任何空用户都会逐天扫描。以上没有生产请求计时数据，不能给出“优化后会快多少”的数字。

## 5. 测试结果与已覆盖模块

| 检查 | 实际结果 |
| --- | --- |
| 后端完整 PostgreSQL 套件 | 801 项，798 通过、3 报错；原因见 T1 |
| 上述 3 个并发用例独立重跑 | 3/3 通过 |
| 前端逻辑单测 | 392/392 通过 |
| 浏览器测试文件 | 共 68 份执行；首轮 48 通过，5 份诊断复测通过，15 份仍未完整通过 |
| 补充接口探测 | 957 次；48 次未捕获异常归为 F2、F3 两类 |
| 未登录探测 | 54 条非健康路由 × 5 种方法，共 270 次均 401；3 条健康路由另有 15 次成功探测 |
| Django 系统检查、模型迁移一致性 | 无问题；无待生成模型迁移 |
| 生产当前状态 | 前端、后端、数据库和跨日 worker 健康；后端 ready 只读请求 200 |

957 次探测包括 285 次经 Django Client 的未登录/健康请求，以及 672 次带测试身份和组织快照的视图级探测；不是 957 次对生产发送的写请求。视图级探测将未捕获异常记录为 500，完整异常保留在证据中。

功能覆盖包括：任务创建/编辑/删除与本体权限，负责人及参与人、私人关注，处理流程与未读，附件上传/下载/删除和失败清理，公司/部门/个人/自定义视图，组织取人，部门布局及权限，标签和任务互转，多选/复制/引用/剪切/移动/删除，日期独立安排及跨日/重启，跨视图引用，幂等队列和版本冲突，文本脑图保存/删除/恢复/左右布局，以及界面草稿、导航保护、选中、尺寸、展开记忆。

现有附件用例里有主动模拟存储失败并预期 500 的场景，该受控故障测试通过，没有将它另算为新 bug。

### 57 条路由逐项记录

路径统一前缀 `/api/task-management/`。第四列来自完整后端套件实际记录到的响应；第五列来自补充探测，含未登录、空输入和异常输入，因此 400/403/404/409 多为预期拒绝，不代表业务失败。

“见说明”表示健康、session 或兼容接口没有采用同一套显式方法装饰器，未将静态推测的方法数量当作接口合同。已停用的 `categories` 和 `settings/categories` 路由实测返回 409 `TREE_SCHEMA_UPDATED`；部门设置写接口按 Auth 组织架构只读原则返回 405。

| # | 路由 | 显式方法 | 原套件观测响应 | 补充探测状态 / 异常 |
| --- | --- | --- | --- | --- |
| 1 | `text-mindmaps` | GET | GET 200 | 200/401；未见未捕获异常 |
| 2 | `text-mindmaps/<uuid:document_id>` | GET/PUT | PUT 200；GET 200；PUT 409；GET 404；PUT 400；PUT 404；GET 401；PUT 401 | 400/401/404/500；RecursionError ×1；DataError ×3 |
| 3 | `tree-operations` | POST | POST 409；POST 200；POST 404；POST 400 | 400/401/500；RecursionError ×1 |
| 4 | `health/` | 见说明 | 直接调用 200 | 200；未见未捕获异常 |
| 5 | `health/live` | 见说明 | 直接调用 200 | 200；未见未捕获异常 |
| 6 | `health/ready` | 见说明 | 直接调用 200；直接调用 503 | 200；未见未捕获异常 |
| 7 | `session/` | 见说明 | GET 200 | 200/401；未见未捕获异常 |
| 8 | `directory/employees` | GET | GET 200；GET 409；GET 503 | 401/503；未见未捕获异常 |
| 9 | `permissions/directory` | GET | GET 503；GET 200；GET 403 | 401/403/503；未见未捕获异常 |
| 10 | `permissions` | GET/POST | POST 409；GET 200；POST 400；POST 200；GET 403；POST 403 | 200/400/401/403；未见未捕获异常 |
| 11 | `workspace` | GET | GET 200；GET 404；GET 403；GET 400；GET 409；GET 503 | 200/401；未见未捕获异常 |
| 12 | `workspace/` | GET | GET 200；GET 404；GET 403；GET 400；GET 409；GET 503 | 200/401；未见未捕获异常 |
| 13 | `views` | GET/POST/PATCH | GET 200；POST 201；PATCH 200 | 200/400/401/409/500；RecursionError ×2 |
| 14 | `views/<int:view_id>` | PATCH/DELETE | DELETE 200；PATCH 403；DELETE 404；DELETE 403；PATCH 200；DELETE 409；PATCH 404；PATCH 400；PATCH 409 | 200/400/401/404/500；RecursionError ×2 |
| 15 | `department-trees/preferences` | PATCH | PATCH 200；PATCH 403 | 400/401/500；RecursionError ×1 |
| 16 | `company-tree/permissions` | GET/PATCH | PATCH 200；GET 200；GET 403；PATCH 409；PATCH 400；PATCH 403 | 200/400/401/403；未见未捕获异常 |
| 17 | `department-trees/<int:department_id>/layout` | PATCH | PATCH 200；PATCH 400；PATCH 409；PATCH 403；PATCH 404 | 400/401/403/409/500；RecursionError ×1 |
| 18 | `department-trees/<int:department_id>/permissions` | GET/PATCH | PATCH 400；GET 200；PATCH 200；GET 403；PATCH 409 | 200/400/401/403/500；RecursionError ×1 |
| 19 | `undo` | POST | POST 200；POST 409；POST 403 | 400/401/500；RecursionError ×1 |
| 20 | `history/<str:target_type>/<str:target_id>` | GET | GET 200 | 200/401/404；未见未捕获异常 |
| 21 | `tasks` | GET/POST | POST 201；POST 403；POST 400；POST 409；POST 401；POST 404；GET 200；GET 403；GET 503 | 200/201/400/401/404/500；RecursionError ×1；DataError ×2 |
| 22 | `tasks/batch-update` | POST | POST 200；POST 400；POST 409；POST 403 | 400/401/500；RecursionError ×1 |
| 23 | `tree-nodes/group` | POST | POST 400；POST 409；POST 403；POST 200 | 400/401/500；RecursionError ×1 |
| 24 | `tree-nodes/batch-presentation` | POST | POST 200；POST 403；POST 409；POST 400 | 400/401/500；RecursionError ×1 |
| 25 | `tasks/<int:task_id>` | GET/PATCH/DELETE | PATCH 200；DELETE 200；PATCH 403；DELETE 403；DELETE 409；PATCH 409；GET 200；GET 403；GET 404；PATCH 400；PATCH 404 | 200/400/401/403/404/500；RecursionError ×3；DataError ×2 |
| 26 | `tasks/<int:task_id>/follow` | PATCH | PATCH 503；PATCH 200；PATCH 400；PATCH 404 | 400/401/500；RecursionError ×1 |
| 27 | `tasks/<int:task_id>/process-read` | PATCH | PATCH 200；PATCH 400；PATCH 404；PATCH 503；PATCH 403 | 400/401/500；RecursionError ×1 |
| 28 | `tasks/<int:task_id>/todo-category` | PATCH | PATCH 404；PATCH 200；PATCH 400 | 200/400/401/404/500；RecursionError ×1 |
| 29 | `tasks/<int:task_id>/process-records` | GET/POST | POST 201；POST 409；GET 200；POST 404；POST 400；POST 403 | 200/400/401/404/500；RecursionError ×1 |
| 30 | `tasks/<int:task_id>/attachments` | GET/POST | GET 200；GET 403；GET 404；POST 201；POST 404；POST 403；POST 400；POST 409；POST 500 | 200/400/401/404；未见未捕获异常 |
| 31 | `attachments/<int:attachment_id>/content` | GET | GET 200；GET 403；GET 404 | 401/404；未见未捕获异常 |
| 32 | `attachments/<int:attachment_id>` | DELETE | DELETE 404；DELETE 403；DELETE 200 | 400/401/404/500；RecursionError ×1 |
| 33 | `tasks/<int:task_id>/move` | POST/PUT | POST 409；POST 403；POST 200；POST 400 | 400/401/403/409/500；RecursionError ×2 |
| 34 | `task-nodes` | POST | POST 201；POST 403；POST 400；POST 409 | 400/401/500；RecursionError ×1 |
| 35 | `tree-nodes/batch-transfer` | POST | POST 403；POST 200；POST 409；POST 404；POST 400 | 400/401/500；RecursionError ×1 |
| 36 | `task-nodes/<int:node_id>/move` | POST/PUT | POST 200；POST 404；POST 403；POST 400 | 400/401/409/500；RecursionError ×2 |
| 37 | `task-nodes/batch-remove` | POST | POST 200；POST 403；POST 409 | 400/401/500；RecursionError ×1 |
| 38 | `tree-nodes/batch-delete` | POST | POST 400；POST 200；POST 409；POST 403 | 400/401/500；RecursionError ×1 |
| 39 | `task-nodes/<int:node_id>/presentation` | PATCH | PATCH 200；PATCH 403；PATCH 409 | 400/401/500；RecursionError ×1 |
| 40 | `task-nodes/<int:node_id>` | DELETE | DELETE 409；DELETE 200 | 400/401/409/500；RecursionError ×2 |
| 41 | `categories` | 见说明 | 原套件未命中；已补探测 | 401/409；未见未捕获异常 |
| 42 | `categories/<int:category_id>/copy` | 见说明 | 原套件未命中；已补探测 | 401/409；未见未捕获异常 |
| 43 | `categories/<int:category_id>/convert-to-task` | 见说明 | 原套件未命中；已补探测 | 401/409；未见未捕获异常 |
| 44 | `categories/<int:category_id>` | 见说明 | 原套件未命中；已补探测 | 401/409；未见未捕获异常 |
| 45 | `todo-timeline/categories` | GET/POST | POST 201；POST 404；POST 400；GET 200；POST 409 | 200/400/401/500；RecursionError ×1 |
| 46 | `todo-timeline/nodes/move` | POST | POST 409；POST 200；POST 404；POST 400 | 400/401/500；RecursionError ×1 |
| 47 | `todo-timeline/nodes/actions` | POST | POST 200；POST 409；POST 403；POST 400；POST 404 | 400/401/500；RecursionError ×1 |
| 48 | `todo-timeline/categories/<int:category_id>` | PATCH/DELETE | PATCH 200；DELETE 200；PATCH 404；PATCH 409；DELETE 404；PATCH 400；DELETE 400 | 400/401/404/500；RecursionError ×2 |
| 49 | `settings/departments` | GET/POST | GET 200；POST 405；GET 503 | 200/401/405；未见未捕获异常 |
| 50 | `settings/departments/directory` | GET | 原套件未命中；已补探测 | 200/401；未见未捕获异常 |
| 51 | `settings/departments/<int:department_id>` | PATCH/DELETE | PATCH 405；DELETE 405 | 200/401/405；未见未捕获异常 |
| 52 | `settings/tags` | GET/POST | POST 409；POST 201；POST 404；POST 400；GET 503 | 200/400/401/403/500；RecursionError ×1 |
| 53 | `settings/tags/<int:tag_id>` | PATCH/DELETE | PATCH 409；DELETE 409；DELETE 200；PATCH 400 | 200/400/401/403/500；RecursionError ×2 |
| 54 | `settings/tags/<int:tag_id>/permissions` | GET/POST/PUT | POST 409；GET 403；GET 200 | 200/400/401/403/500；RecursionError ×2 |
| 55 | `settings/categories` | 见说明 | 原套件未命中；已补探测 | 401/409；未见未捕获异常 |
| 56 | `settings/categories/<int:category_id>/copy` | 见说明 | 原套件未命中；已补探测 | 401/409；未见未捕获异常 |
| 57 | `settings/categories/<int:category_id>` | 见说明 | 原套件未命中；已补探测 | 401/409；未见未捕获异常 |

## 6. 浏览器失败项的诊断明细

以下 5 份在不改产品代码的情况下完成复测：

| 用例 | 首轮原因 | 审计复测 |
| --- | --- | --- |
| mindmap-collapse-memory | 使用 Vite preview，临时源码目录缺少 dist | 补入本次正式构建，14 项通过 |
| personal-work-references | 审计指定静态入口遗漏 `?view=personal` | 修正入口，通过 |
| unified-personal-memo | 测试虚拟时钟未让拖动后的防误点击窗口过期 | 仅临时测试推进 400ms，7 次移动及后续剪切、粘贴、创建、刷新、看板切换通过 |
| calendar-outgoing | 切入懒加载看板后立即统计筛选控件，未等待挂载 | 等待看板/筛选可见后通过，确认实际筛选入口存在 |
| task-edit-recipients | 个人场景用旧共享树夹具，缺当前每日安排字段及创建人信息 | 换当前协议夹具后，个人、公司、部门及旧来源场景的编辑/改负责人/清空/转交/附件全部通过 |

上述临时测试调整只存在于审计副本，没有改仓库正式测试文件。

剩余 15 份：

| 测试文件（省略 .browser.test.mjs） | 首个失败点或不适用条件 | 判定 |
| --- | --- | --- |
| calendar-incoming | 仍期待只有三个集合入口，实际新增“全部” | 旧 UI 断言；后续未跑完 |
| calendar-week-selection | 内容根选择器同时匹配“我的任务”和“备忘录” | 选择器不唯一；后续未跑完 |
| calendar-reschedule | 后段等待旧规则自动出现的外部任务 | 旧日期夹具/规则；不能据此认定当前每日移动失败 |
| department-tree | 期待本部门固定查看、主管可被移除等旧权限行为 | 规则已变更；新默认/固定权限由专用权限用例覆盖，本文件后续未跑完 |
| four-view | 期待底部仍有独立“他人交办我的”页签 | 已取消的旧入口 |
| custom-view-quick-create | 等待只读编辑框，自己挂起刷新且失败后未释放 | 测试机制问题；相关后续子用例超时 |
| personal-work-source | 期待日期下自动有“他人交办我的”节点 | 与当前每日独立安排不符 |
| personal-work | 等待旧“时序视图”根名称 | 旧 UI 断言 |
| task-label-conversion | 在旧共享树日期夹具里等一个不再出现的节点 | 旧前置条件；本文件 UI 转换流程未覆盖完，后端转换用例通过 |
| task-initiator | 打开详情就要求发起人字段可见 | 新详情默认折叠；需先展开或进入编辑 |
| timeline-day-picker | 固定统计 50 个 radio，实际为 52 | 新导航入口导致旧总数失效 |
| timeline-restart | 等待外来任务自动出现在日期里 | 旧日期夹具/规则 |
| timeline-rollover | 等待旧结构中自动生成的日期任务 | 旧日期夹具/规则 |
| todo-placements | 等待已移除的“其他/uncategorized”日期节点 | 旧节点定位 |
| todo-timeline | 等待已取消的“选择周次”下拉框 | 旧 UI 断言 |

保留这些未完成覆盖的事实。只有更新前置条件并跑完后，才能把相应整份用例算作通过；不能删掉失败断言就宣称功能正常。

## 7. 证据位置、检查边界与处理顺序

原始证据目录：`/tmp/task-system-audit-20261108-AWEu1h/`。

长期留存的打包证据：`backups/apps/task-management/audits/task-system-deep-audit-20261108-AWEu1h.tar.gz`。

主要文件：

- `backend-full.log`：801 项完整后端结果。
- `backend-concurrency-rerun.log`：3 项独立重跑。
- `backend-endpoint-coverage.json`：实际调用的处理器、状态与测试用例名。
- `endpoint-probes.json` / `endpoint-probes.log`：957 次探测及异常栈。
- `focused-probes.log`：跨日逐用户故障隔离复现。
- `frontend-units.log`：392 项前端单测。
- `browser-results.json`：首轮 68 份运行记录；`browser-logs/` 同时保留后续复测结果。
- `runtime-summary.json`：当前生产容器保留日志的脱敏计数。

当前容器保留日志没有发现 traceback/5xx 标记，但容器近期重新发布过，样本很少，不代表完整 24 小时业务历史没有异常。

没有覆盖真实钉钉客户端/中文输入法人工验收、真实 Auth 服务故障切换、多用户生产压力与网络抖动的端到端计时。隔离测试证明的是受测代码路径的结果，不等于所有生产数据组合都无 bug。

建议先处理 F1，再统一处理 F2/F3；同时修复 T1/T2，恢复可靠的回归门槛。性能优化先关注任务转标签全量扫描与跨日共享锁，修复后用规模化隔离数据测量效果。
