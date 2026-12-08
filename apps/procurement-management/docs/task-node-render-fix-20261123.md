# 任务节点详情空白修复

## 原因与范围

`TaskFlowPreparation.vue` 在监听浮层状态时仍读取 `routedProduction.value`，该变量随旧生产执行界面退役已删除。打开备料节点时，Vue setup 的监听求值抛出 `ReferenceError: routedProduction is not defined`，组件不能完成初始化，形成详情空白。与第四个按钮的显示名称无关。

仅删除该失效状态源；图纸、预留取消、成品入库、备料表单及生产需求下发继续通过现有状态维护浮层保护。第四个按钮保持“车间生产”，不恢复生产执行功能。没有后端、接口、迁移或生产数据变更，保留其他工作树修改。

## 验证

- 新增 `frontend/tests/task-node-render.browser.test.mjs`，挂载真实 `TaskExecutionFlow → TaskFlowPreparation`，修复前 1440px 用例复现上述 ReferenceError；修复后 768、1024、1440px 三项通过。覆盖详情打开、产品表与入口显示、需求弹窗打开／关闭的覆盖状态、详情卸载重进和刷新后节点聊天展示，断言 Vue 与浏览器均无运行错误。API 使用隔离 mock，不写正式业务。
- 复用 `production-demand-dispatch.browser.test.mjs` 六项需求下发、权限门控、失败重试和身份切换回归，合计九项浏览器检查通过。
- `node --test tests/task-execution-flow.test.js` 十项通过。
- 通过 `python3 scripts/frontend-release.py build --app procurement-management --env-file server.env.docker --source-root backups/apps/procurement-management/task-node-render-20261123-092759/source` 完成隔离构建。仅有既有大 chunk 提示。源码与构建位于上述新盘目录，写入前已核实 `/dev/sda` XFS 及指定 UUID。
- `frontend-preview.service` active；22014 预览返回的组件已不含 `routedProduction`，且包含“车间生产”文案。

## 交付状态

统一预览：<https://oa.hzmaijie.com:4433/__preview/start?app=procurement-management>。已于 2026-11-23 22:31:18（北京时间）随 `all-pending-20261123-142401` 正式发布；未使用正式身份执行生产业务写入。没有新技术债务或临时妥协，既有生产端联调事项保持。
