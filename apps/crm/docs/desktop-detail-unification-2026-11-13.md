# 桌面详情统一

本次详情统一最初仅更新前端预览；用户确认部署后，已于北京时间 2026-11-13 11:14 随 `detail-unification-20261113` 正式发布。详情统一本身未修改后端、数据库或手机专属源码；发布批次另包含此前确认的拜访部门与招采区域配套后端。按照平台与前端组件复用规范，保留现行客户信息布局及业务权限。发布范围及回退见[发布记录](../../../.codex-artifacts/crm-detail-release-20261113/release.md)。

## 唯一实现

| 详情 | 当前唯一实现 | 已统一的入口 |
| --- | --- | --- |
| 客户 | `frontend/src/components/crm/CrmCustomerManagement_web.vue` | 客户列表/地图、拜访、商机、业务员信息、招采、首页、工作日志 |
| 商机 | `frontend/src/components/crm/CrmOpportunityFunnel_web.vue` | 商机管理、客户内商机、拜访/日志关联商机、招采情报、我的待处理、首页 |
| 拜访 | `frontend/src/components/crm/CrmVisitDetailDrawer_web.vue` | 拜访、客户、商机、业务员信息、招采 |
| 历史 | `frontend/src/components/crm/CrmHistoryDrawer_web.vue` | 上述桌面详情入口 |

原 `Local` 详情文件保留轻量转发，透传属性、事件及公开 dirty/busy 方法，不再存储另一套表单和保存代码。两个招采页面也是入口配置，`procurementMyPending` 保留当前用户限定、过滤条件、计数键和事件。

本轮备份中，22 个入口文件合计 40,393 行，统一后为 349 行；减少 40,044 行旧入口代码。必要的招采筛选、人员名称及详情字段逻辑已迁入商机唯一实现，因此此数字不是全仓库净减少行数。未使用的历史无终端后缀源码、手机实现以及合同审批专用业务表单不属于本次迁移范围。

## 修正的差异与保护

- 旧客户入口缺少最新客户关系、合作产品、经销商大客户信息与完善度等内容，统一采用当前客户管理表单；隐藏的旧工商字段继续保留其数据。
- 只读入口明确传递 `readOnly`；服务端拒绝编辑或详情尚未成功加载时，不提供保存、删除入口。拜访只读权限与客户资料权限分别判断。
- 父页面聚合嵌套客户、商机、拜访的未保存状态。拜访页面不再在“目标已消费”时误清空客户抽屉打开状态，真正关闭后才解除下层保护。
- 子详情打开时保护父详情，统一 Esc/Tab 行为及客户详情焦点归还；客户内的商机列表同样上报详情打开状态，修复仅抽屉模式上报导致父客户未受保护的问题。表单错误定位只查询当前抽屉，避免多个实例互相定位。
- 统一客户保存完成发出 `customer-saved`，商机和拜访入口更新已加载客户，避免保存后仍显示旧名称。
- 移除客户详情末尾永远不显示的旧拜访抽屉模板。

## 验证

所有业务 API 均使用隔离模拟，没有写入生产业务数据。

- `npm run build`：通过；仍存在原有的大资源包提示。
- `customer-detail-tabs.browser.test.mjs`：客户六入口、商机六入口、招采两入口、编辑/保存/只读/拒绝权限、版本冲突与失败重试、客户与商机双向嵌套（父抽屉保护、焦点、草稿保留/放弃）、工作日志完善入口。
- `customer-personnel.browser.test.mjs`：六入口不复活历史人员；`visit-customer-business.browser.test.mjs`：保存当前字段时保留隐藏工商数据。
- `visit-entry.browser.test.mjs`、`visit-permissions.browser.test.mjs`：桌面/手机真实拜访入口及六种详情入口的权限检查。
- `mall-opportunity-amounts.browser.test.mjs`：原商机看板金额及异常说明回归。
- 使用本轮本地构建产物运行 `crm-home.browser.test.mjs`、`worklog-registration.integration.browser.test.mjs`：首页各身份、审批/情报处理、日志与客户/商机详情全流程，以及 2560/1440/1024 宽度通过。
- 脚本及模板的未绑定名称扫描、公共遮罩静态检查、改动文件空白检查通过。与本轮备份比较，21 个手机专属 Vue 文件无变化。

早期失败来自旧测试定位仍寻找已移除的登记按钮/工商字段，以及将构建资源测试误指向 Vite 热更新服务；已改用当前入口与本轮构建产物验证，不以这些失败修改产品业务规则。

截图：`.codex-artifacts/crm-detail-unification-20261113/`，其中 `home-built/`、`worklog-built/` 为真实构建流程。

源代码改动前备份：`backups/crm-detail-unification-20261113-Njcc42/source-before.tar.gz`，存放于新盘的统一备份目录，包含此前用户未发布修改，不能整包覆盖恢复。
