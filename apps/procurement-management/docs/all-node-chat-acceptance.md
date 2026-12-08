# 全流程节点聊天

日期：2026-11-05。

## 范围与权限

桌面任务详情的 11 个流程节点共用 `TaskFlowChat`：接单审批、任务接收、备料、装配、检验、入库、出库、辅费登记、发票、付款、归档。分栏和详情抽屉使用同一实现；手机继续使用原有详情及记录表单。

- 消息按任务、节点保存，节点标题使用实际名称。接单审批和任务接收不再要求先接收任务才能留言。
- `canComment` 与 `canEdit` 分开：主管和任务所属采购员可在全部节点留言；财务在辅费、发票、付款节点留言；原装配经办、生产岗位的装配留言权限保留。对象查看范围仍由采购原有权限决定。
- 检验、入库、出库的业务字段和回执继续只读。留言不改变审批状态、完成数量或节点进度。
- 聊天仅返回 `kind=chat` 与不含结构化业务结果的历史 `kind=note` 主动留言，且必须有正文或已上传的聊天附件。普通办理备注单独使用 `kind=operation-note`；备料登记、登记更新、装配计划、交付及检验等自动业务记录不进入聊天。业务记录及附件继续保留，业务操作在“节点操作记录”查看。图纸/BOM 自动标识记录仍不出现在聊天中。
- 附件发送、部分失败重试、下载及原记录人/主管补充权限沿用真实 API。任务归档后聊天记录可查看，发送和上传被禁用。
- 节点切换、详情关闭等离开路径继续通过草稿保护，提交中禁用重复操作。

## 数据读取

`taskFlow.records` 按全部流程节点 ID 返回列表，空节点返回空数组。`intake_approval` 保持原始 ID，不因接口字段驼峰化而变为另一键名。

旧详情和新流程详情共用批量记录查询，读取一张任务的全部节点记录及其附件使用两次查询（没有记录时只查询一次），不随节点数或消息数增加逐条查询。

聊天投影从同一次批量读取结果中按消息类型筛选，不按正文内容判断。用户主动发送与系统操作相同的文案仍正常显示；旧详情的办理记录读取及业务附件关联保持原有数据。

后端聊天响应不返回 `resultObject`。前端独立核对消息类型、节点及正文/附件，不再使用业务结果补充聊天正文，也不再按“备料”等正文关键词收集操作记录或因“催办”“办结”文案排除真实留言。只有附件的聊天直接显示文件，不产生“附件”占位正文；创建后尚未上传附件的空记录暂不进入消息列表。

## 验证方式

当前回归结果：后端系统检查、46 项相关后端测试、207 项前端单元测试、10 项浏览器回归及前端构建通过。浏览器其中 9 项在同次运行中通过，普通办理备注的补充回归在最终类型修复后单独通过。本次未修改模型，无新增迁移。

后端检查与相关测试：

```bash
DB_ENGINE=sqlite SQLITE_NAME=:memory: .local/venvs/procurement-management/bin/python \
  apps/procurement-management/backend/manage.py check
DB_ENGINE=sqlite SQLITE_NAME=:memory: .local/venvs/procurement-management/bin/python \
  apps/procurement-management/backend/manage.py test \
  procurement_management_api.business_tests.test_node_chat \
  procurement_management_api.business_tests.test_execution_detail \
  procurement_management_api.business_tests.test_task_flow_alignment \
  procurement_management_api.business_tests.test_node_activity \
  procurement_management_api.business_tests.test_technical_record_visibility --noinput
```

前端检查：

```bash
npm --prefix apps/procurement-management/frontend test
npm --prefix apps/procurement-management/frontend run build
PROCUREMENT_TEST_PYTHON="$PWD/.local/venvs/procurement-management/bin/python" \
  node --test --test-concurrency=1 \
  apps/procurement-management/frontend/tests/all-node-chat.integration.test.mjs \
  apps/procurement-management/frontend/tests/technical-refresh.integration.test.mjs
```

专项测试覆盖所有节点的发送、刷新持久化和节点隔离；接收前留言；仓储只读节点的附件失败重试、下载；未分配采购员的只读状态；财务岗位、代理身份、无对象权限、归档锁定；两次查询读取全部记录和附件。浏览器覆盖 1440×900 分栏、1024×900 抽屉，以及 390×844 手机原详情回归，检查页面无横向溢出、无运行时错误。

测试使用临时 SQLite、附件目录、测试身份和隔离浏览器，结束时自动清理验收数据，不写开发业务库。本次不涉及模型或数据库迁移，不执行部署。

## 自动办理记录混入聊天的回归修复

批量读取节点记录时曾仅排除 `technical`，备料登记及装配办理记录因此被当作聊天返回。现由后端聊天投影限定 `chat/note`，共用查询仍保留完整业务记录及附件，不新增查询，也不删除历史业务数据。

先运行回归测试复现：备料聊天多出 2 条业务记录，装配聊天多出 3 条业务记录。修复后 `manage.py check`、37 项相关后端测试和 5 项全节点聊天真实 API 浏览器测试通过。后端覆盖备料登记、登记更新、装配计划、交付、检验，以及相同文案的主动聊天、历史留言和附件关联保留；浏览器实际保存成品采购登记，确认其在操作记录中可见而聊天为空，随后发送相同操作文案并刷新，确认主动消息仍保留。

后端回归范围：`test_node_chat`、`test_task_flow_alignment`、`test_node_activity`、`test_technical_record_visibility`；浏览器使用 `all-node-chat.integration.test.mjs`。本次未修改前端运行代码、模型或权限规则。

## 聊天内容边界补充修复

补充回归复现了两条残留路径：带结构化业务结果的旧备注仍会作为留言返回；前端收到混合详情时，接单审批消息列表显示 16 条记录而非 3 条真实消息。现将正文与业务结果读取彻底分开，前后端均按消息标记过滤；旧入口删除了根据正文关键词推断节点的逻辑。普通办理备注另存为 `operation-note`，使用原有业务编辑权限及附件规则，在原详情的相关记录查看。

后端覆盖结构化业务备注、空记录、纯附件消息、普通业务备注的保留与权限；浏览器向全部 11 个节点提供混合记录，检查只渲染主动聊天、历史留言及聊天附件，且用户包含业务或催办术语的真实消息不被误删。另通过原办理表单提交普通备注并切回桌面，确认其保留在相关记录而不出现在聊天中。验收继续使用临时数据库及附件目录，结束后自动清理。

## 截图

- [接单审批聊天，1440](evidence/all-node-chat/intake_approval-1440.png)
- [检验聊天，1440](evidence/all-node-chat/quality-1440.png)
- [出库聊天和附件，1024 抽屉](evidence/all-node-chat/shipping-drawer-1024.png)
