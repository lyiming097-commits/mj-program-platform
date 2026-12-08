# 批量生产办理按钮位置修复（2026-11-26）

**正式状态：2026-11-26 15:44:17（北京时间）已纳入 `all-pending-20261126-070929` 配套发布。** 详见[正式发布记录](deployment-all-pending-20261126-070929.md)；下文测试和预览描述保留开发时点事实。

备料“关联生产任务”中，批量生产办理按钮原先依赖 `.pm-production-toolbar > :last-child` 将禁用提示容器推向右侧。未选择时该容器为 `inline-flex`；勾选后容器变为 `display: contents`，自身不再生成布局盒，自动左边距失效，按钮回到左侧。

修复为独立的 `.pm-production-batch-action` 布局容器，由该容器持续承担右对齐和不收缩约束。内部继续复用原禁用解释、选择校验及办理事件，未修改公共提示组件或业务逻辑，仅修改 `TaskProductionOrders.vue`。其他工作树修改保留。

隔离环境已复现旧问题：768、1024、1440px 下，部分选择和全选均导致按钮左移，清除后恢复。修复后同三种宽度中，未选、部分选择、全选及清空选择的按钮横纵坐标一致，测量位移均为 0px，按钮右侧与工具栏右侧一致。检查使用现有批量生产夹具，未在生产创建或更改业务数据。

既有 `production-batch-handling.browser.test.mjs` 全部 8 项通过，涵盖跨产品批量编制、保存、不自动下发、来源变化、权限／旧后端保护、未保存保护、重复提交及精确复用范围。显式指定 `server.env.docker` 的冻结源码统一构建通过；既有公共大分块提示保留。本次不新增维护测试文件，使用既有回归及一次性布局核对。

证据：[验证摘要](evidence/production-batch-button-position-20261126/verification.json)、[修复前测量](evidence/production-batch-button-position-20261126/before.json)、[修复后测量](evidence/production-batch-button-position-20261126/after.json)、[浏览器回归](evidence/production-batch-button-position-20261126/browser.log)、[构建日志](evidence/production-batch-button-position-20261126/build.log)。同目录包含三种宽度下选中及清空后的截图。

[统一预览](https://oa.hzmaijie.com:4433/__preview/start?app=procurement-management) 已加载修复后的模块，现已正式发布。真实授权用户与代理身份的生产办理未在本次执行；其他待发布功能沿用各自的验证边界。无新增技术债务或临时业务妥协，配套发布已完成。
