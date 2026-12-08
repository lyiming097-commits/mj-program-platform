# 负责人本人提交与错误提示修复

2026-11-27：学校源服务不再排除作为负责人的提交人本人；有效身份、组织、范围、事务锁及负责人可用性检查保留。本应用映射项目 `proposal_recipients`，标注提交前接收人为空时显示业务原因，保留文字及位置；普通输入在尝试发送时说明原因。

BFF 不将 `items` 下标、`client_id`、UUID 和字段名拼入可见提示，保留原始字段及状态。前端兼容旧 BFF 的结构化 `fields`。完整原因、验证及发布边界见 `/usr/local/mj_prototype_proposal/docs/提议与标注/提交与处理/负责人本人提交与错误提示修复.md`。

本应用类型检查、显式发布配置构建、7 项 BFF 验证、3 项错误格式化验证及 Chromium 三档尺寸模拟接口检查通过。源端隔离检查与迁移一致性通过。临时 PostgreSQL 已清理。

本轮不发布生产、不维护历史离线 HTML，不新增技术债务。统一预览连接生产 API，负责人本人提交需源端规则部署后完整生效。

- 内部端：https://oa.hzmaijie.com:4433/__preview/start?app=prototype-management
- 校方／独立后台：https://oa.hzmaijie.com:4433/__preview/start?app=prototype-proposal
