# 三级采购应用权限

状态：已于2026-11-14北京时间16:47:32正式发布三级权限及授权转换；主管未自动分配。沿用本文原路径以保留已有链接，证据及回退见[联合发布记录](deployment-all-pending-20261114.md)。

| 权限 | 普通业务办理 | 审批 | 应用设置 |
| --- | --- | --- | --- |
| 应用管理员 `admin` | 全部 | 全部 | 全部 |
| 采购主管 `supervisor` | 全部 | 全部 | 无 |
| 采购人员 `purchaser` | 全部 | 无 | 无 |

审批包括接单审批、普通/辅料/委外采购合同审批、辅费先付后票批准及撤销批准、发票财务核验与退回、付款申请核对/受理及审批退回。HTTP 入口和业务服务分别校验 `can_approve`；采购人员直接请求返回 `403 APPROVAL_REQUIRED`，不改变单据，幂等重放也会重新校验当前身份权限。共用 `ensure_finance` 仍校验普通业务权限，付款登记、更正、作废、退款、提交审批、接收、下单、查看审批历史继续开放给采购人员。

指定采购负责人、审批人及需求人保留为业务分工，不增加“仅指定审批人办理”或“禁止审批本人单据”的限制。新选或变更合同审批人须具有管理员或主管权限；历史指定保留回显，未改指定时不强制替换。实际接收人在接收记录中保存，实际合同审批人独立保存在 `reviewedByUserId`，历史空值不反推。状态、版本、数量、库存预留、幂等、归档和审计约束继续生效。仓储事实仍来自仓储回执。

## 规则与接口

管理员沿用 `permissions` 表及端点；两种业务角色沿用 `business_role_rules` 和 `access/rules`，接受 `supervisor`、`purchaser`。每种角色独立计算直接人员、部门、部门含下级和排除规则，排除优先。多角色重叠时按管理员、主管、采购人员顺序确定有效角色，主管自动具备普通业务能力。白名单沿用 Auth 对当前有效用户返回的 `canUseSystemAdmin`；代理按被代理身份及其能力计算，不继承操作者权限。

`access/me` 返回 `permissionsVersion: 3`、有效 `roles`，以及 `capabilities.canUseBusiness`、`canApprove`、`canManageSettings`。兼容 `reviewIntake` 等于实际审批能力。`access/rules` 响应也提供 `permissionsVersion: 3`。完整设置和设置目录仅管理员可访问；业务人员只读 `settings/global?projection=context` 和具体账套的 `settings/business?projection=context`。

权限页保留现有三段布局及桌面、手机差异。保存主管规则时合并保留采购人员规则，反向同样处理；管理员规则继续独立保存。请求携带 `revision`、`orgRevision`，409 保留草稿、不自动重试。预览连接旧后端时，即使业务规则为空也阻止保存新业务角色，避免覆盖旧岗位。新审批人选择仅显示管理员和主管，失效历史指定可回显为禁用项。

车间排单的人员、每日工时、接续时间和装配分工小组仍是普通业务参数；公共工艺与标准工时属于设置。

## 迁移与发布

保留 `0068_two_level_permissions` 的实际审批人字段及 `0069_merge_business_roles` 的旧岗位合并规则，追加 `0070_three_level_permissions`，仅扩展角色选择、不新增权限表或主管授权。旧 manager、purchaser、handler、sales、production、finance 均按原转换规则并为采购人员，原应用管理员保留，主管初始为空，发布后由管理员手动配置。

`0069` 按授权并集去重；涉及跨旧岗位排除时使用 Auth 权威组织快照，Auth 不可用或出现未知岗位则原子失败。转换前后规则和版本写入审计，逆向转换保护发布后的授权变更，不能直接覆盖恢复。

统一预览：<https://oa.hzmaijie.com:4433/__preview/start?app=procurement-management>。前端预览继续连接生产 API；新后端权限在隔离 PostgreSQL/API 中验收。

用户确认后再配套发布采购前端、后端及两个 worker。发布前检查新盘挂载，将源码、配置、数据库、授权和运行镜像备份至 `backups/apps/procurement-management/`。失败恢复配套镜像并按备份核对授权，保留真实业务数据，不覆盖后续权限变更。备份与逐项验证证据见 `backups/apps/procurement-management/three-level-permissions-20261114-071020/verification.md`。
