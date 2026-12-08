# 部门分配及此前预览改动发布

用户明确要求“部署，并且修改任务分配人”后，于北京时间 2026-11-17 14:22 完成 `departments-20261117-v1` 发布、初始化及上线验证。原入口生效，前端、API、timeline worker 同版；数据库和其他应用没有重启。

## 已生效内容

- 公司本体来源任务只选一个部门；部门／个人来源只选一位人员，均允许留空。节点、标题 `@`、详情、转交、批量设置及服务端校验保持一致。引用按本体来源判定，不因当前位置改变；不新增部门成员的业务权限。
- 迁移 `0081_task_department_assignment` 已应用，新增独立部门字段和名称快照。
- 公司来源原生任务中的 78 条旧人员分配已初始化：63 条改为实际唯一最小所属部门；施绮颖 14 条和鲍泽坤 1 条按用户明确选择清空分配对象。原先未分配的任务保持。当前 160 条公司任务中，63 条分配部门、97 条未分配，没有残留人员分配。
- 此前已完成的普通滚轮缩放恢复／降低灵敏度、双指平移与捏合保留、每日交办提醒按列数自适应且每列 240px、无开始日期显示待开始、日历拖动只调整安排而不改业务日期，一并发布。

初始化从 Auth 正式组织接口取得版本 5182 的快照，使用已核对的人员 ID 处理两个例外。正式计划与演练的摘要一致。在同一事务内锁定工作区和任务，检查全部非分配业务字段、位置及历史接收记录均未变化后提交；每条递增版本、写审计，共 78 条。永久标记 `company-department-assignment-20261117` 已写入，重复执行返回 0 条修改。没有删除任务、调整开始／预计完成日期、任务状态或布局，也没有发送业务消息。

## 验证及发布范围

- 冻结发布输入上的后端 1,203 项 PostgreSQL 测试、前端 492 项单测、构建、Django check 和迁移遗漏检查全部通过。
- 生产备份在无外网隔离 PostgreSQL 恢复，迁移和 78 条分配初始化演练通过；正式初始化重复完成同样的字段保留核对。
- 候选 15 条浏览器流程最终通过：14 条首轮通过，手势用例旧夹具把无开始日期任务当作进行中；为明确测试进行中列表补上开始日期后，该条独立复验通过。仅改测试数据，没有修改业务代码迎合测试。
- 正式入口的全部 15 条浏览器流程一次通过，覆盖公司／部门／个人与跨视图引用的分配选择、`@`、新建、详情、转交、日期拖动／重试／手动日期、画布手势及交办提醒。浏览器业务接口使用模拟数据，不向生产写测试任务。
- 新旧哈希资源、HTML 缓存策略、健康端点、无凭据 401、API／worker 源码哈希、挂载保持及三个服务健康检查通过。容器前后对比仅任务前端、API、worker 改变。共享依赖沿用上一正式冻结输入，未发布工作区中无关的共享组件修改。

镜像：`mj_program/task-management-frontend:departments-20261117-v1`、`mj_program/task-management-backend:departments-20261117-v1`。

## 备份和回退

发布目录：`backups/apps/task-management/department-release-20261117-AysXdf/`。写入前确认 `/dev/sda` XFS UUID `b6a8a116-d267-4755-b300-758729d7750b`。数据库、附件、旧镜像和源码／构建输入及校验和均位于该目录；切换前另保存 `pre-switch.dump`。

主要证据：`backend-release-tests.log`、`frontend-unit.log`、`migration-rehearsal.log`、`initialization-rehearsal.log`、`initialization-production.log`、`production-assignment-audit.json`、`candidate-browser.log`、`candidate-gestures-final.log`、`published-browser.log`、`public-verification.log`、`final-verification.log`、`deployment-completed.txt`。

上一正式版本是 `mindmap-20261117-v1`，旧镜像保存在 `previous-images.tar.gz`，冻结 Compose 与 `rollback.override.yaml` 保留。初始化前若回退旧后端，先执行目录中的 `rollback-compatibility.sql` 给新名称列补空字符串数据库默认值，避免旧版本新增任务时遗漏该非空列；保留新增字段及数据。初始化已经提交后，旧前端／后端不能表达部门分配，应优先修复新版本；不能仅回退镜像就宣称恢复旧分配，更不能整库恢复覆盖上线后的业务数据。任何数据回退均需逐条核对新版本和审计。

临时候选容器和隔离测试数据库在最终核验后移除，业务备份和验证证据保留。后续继续先预览、用户明确要求后再部署。
