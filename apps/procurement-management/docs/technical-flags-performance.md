# 图纸与 BOM 技术标识响应排查

验证日期：2026-11-04。范围为采购任务执行详情的备料节点，桌面分栏与详情抽屉。

## 原因

一次点击会触发两轮全量工作台加载：

1. `useServerProcurement.command()` 等待技术标识 POST 成功后，调用 `reload()`。
2. `TaskFlowPreparation.technical()` 随后发送 `reload` 事件，经详情抽屉再次触发工作台 `reload()`。

每轮都读取权限、主数据、任务、采购、库存、生产、BOM 和设置，再重新读取执行详情及催办信息。`ServerReminderActions` 的监听函数还会在无关的状态对象变化时重新创建比较数组，引发额外催办查询。

隔离浏览器实测：技术标识 POST 网络请求约 92ms，但点击至界面重新可操作约 3,960ms，其中 POST 返回后的等待约 3,597ms。

开发容器只读测量使用真实开发库、真实 Auth 目录和系统管理员上下文，统计 Django view + render，不含 HTTP 网关及 Auth 目录耗时：

| 读取 | 耗时 | SQL 数 | 响应大小 |
| --- | --- | --- | --- |
| 全部任务列表，66 张任务 | 804ms | 28 | 2,396,467 字节 |
| `MJ-2026-09-017` 执行详情 | 587ms | 245 | 179,494 字节 |

Auth 目录读取单独约 26ms。没有对该开发任务发送技术标识写请求。

## 修复

- 桌面技术标识提交显式选择执行详情刷新，复用真实 POST 返回的 `taskVersion`，只同步当前任务的两个前端版本投影。
- 保留来源、BOM 预览和全局数据修订号；本次技术标识修改没有改变这些业务事实。
- 通过独立的 `reload-execution` 事件只读取一次当前任务的执行详情，使用服务端结果更新技术标识及节点记录。
- 催办组件按实际依赖值分别监听；节点、账套、身份及全局数据修订变化时仍会重新读取。
- 其他命令保留原有刷新策略。未修改后端接口、权限、数据库结构和业务完成率规则。

## 验证

`technical-refresh.integration.test.mjs` 使用临时数据库、真实 Django API、隔离身份和媒体目录，结束后自动清理。测试挂起无关任务列表响应，验证保存成功后 1.5 秒内恢复操作；同时检查每次只读取一次执行详情、正反切换、连续提交的版本、聊天记录、刷新持久化和失败重试。

修复后同一隔离场景中，首次点击至界面可操作约 0.55 秒，连续反向切换约 0.30–0.34 秒；保存返回后的等待约 0.20 秒。这些是隔离验收数据，真实页面仍受当前任务详情读取与网络耗时影响。

运行方式：

```bash
PROCUREMENT_TEST_PYTHON="$PWD/.local/venvs/procurement-management/bin/python" \
  node --test apps/procurement-management/frontend/tests/technical-refresh.integration.test.mjs
npm --prefix apps/procurement-management/frontend test
npm --prefix apps/procurement-management/frontend run build
```

审批刷新回归通过；其入口增加等待默认接单审批节点定位完成，避免自动定位过程中菜单卸载干扰测试。前端 198 项单元测试及构建通过。没有部署，也没有向开发库写入验收业务数据。

## 2026-11-05 展示调整

已删除图纸、BOM 状态切换时自动创建聊天记录的代码，后续操作只保存技术状态和独立审计。已有 `kind=technical` 历史记录继续从节点记录投影中排除。原“流程动态”已改为[节点操作记录](node-operation-records.md)，仅展示当前节点的关键业务事件，排除 `task_flow_technical` 与聊天的 `execution_node_record` 审计。用户主动发送的聊天和附件仍在聊天区域展示；按记录类型过滤，不匹配消息文本。

`test_technical_record_visibility.py` 验证两个标识正反切换不新增聊天记录、独立审计保留、历史记录隐藏、手动消息保留和动态过滤。浏览器回归覆盖 1440 与 1024 桌面宽度、刷新后的历史记录过滤、手动消息展示及原有局部刷新和失败重试。
