# 固定物料采购分工与待制单分派

发布状态更新：已随 `all-pending-20261118-151602` 正式发布并完成上线核验，迁移截至 0089。下文“尚未发布／待确认”为实施时点记录；以[最新正式发布记录](deployment-all-pending-20261118-151602.md)为准。

本次实现按采购物料 UUID 指定允许采购人员，并将预采购的登记人与余额采购负责人分开。只进入[统一前端预览](https://oa.hzmaijie.com:4433/__preview/start?app=procurement-management)，没有部署正式前后端、执行生产迁移或修改真实分工。预览继续连接生产 API；旧后端下显示“后端待发布”，完整办理链路使用隔离数据库和真实 Django API 验证。

## 业务行为

- 桌面“采购设置 → 产品与采购分工 → 固定物料采购分工”搜索物料，显示编码、名称、规格、单位，维护一名或多名允许采购人员。人员来自 Auth 目录及现有采购岗位资格，规则跨账套、跨产品生效。
- 产品负责人按原方式登记预采购；名单单人自动分派，多人必须明确选择。服务端重新验证物料、规则版本、名单及人员资格，不默认选择首人。
- 桌面待制单区分登记人与采购负责人，默认本人，可按负责人、登记人查看及导出。别人的受限余额只读；当前接收人或设置管理员可填写原因后移交余额。重复登记不能代替移交。
- 保存分工先预览所有账套中受影响的未制单记录数和剩余数量。保留仍有效且在新名单内的接收人；否则单人自动分派，多人明确选择存量接收人。删除规则恢复登记人；登记人失效时必须指定有效接收人。
- 规则保存、余额改派、行版本及审计在同一事务完成。预览过期、人员/余额/规则发生变化时拒绝保存，保留草稿，重新预览不会携带已经失效的接收人选项。
- 制单只合并同账套、同接收人的来源，继续执行共同供应商、余额、BOM、物料及数量校验。受限或已移交的余额仅接收人本人可制单，采购单负责人也必须是接收人。
- 固定物料限制覆盖直接采购、BOM 执行创建、采购单修改/分配/合并、供应商原件合同、合同生成、提交及下单。管理员审批权限保留，但不能代替受限采购人制单或修改合同。
- 手填行优先绑定 UUID；没有 UUID 时仅使用明确编码及单位核对，不根据名称推测。受限编码无法确定单位身份，或有固定规则时无编码手填，要求选择物料档案。
- 新单冻结物料规则和接收人，后续规则修改不追溯修改已有采购单、来源分配或合同签名。撤销采购单释放余额按现行规则分配；需选择接收人时先展示选项，获取失败不能继续撤销。
- 未配置规则的物料沿用原办理方式。手机布局和入口保留，共享后端执行同样限制；旧客户端无法选择多人接收人时明确提示到新版桌面办理。没有恢复已退役的系列负责人规则。

## 接口与数据

接口前缀为 `/api/procurement-management/`，沿用原身份验证、业务权限、乐观版本和审计。

| 接口/字段 | 增量契约 |
| --- | --- |
| `GET settings/global` | `catalog.materialPurchasingPolicy = "fixed_material_v1"`；公共设置增加 `productRules.materialPurchasers[{itemId,userIds}]` |
| `GET bootstrap` | `access.features.fixedMaterialPurchasers = true` |
| `POST settings/material-purchasers/preview` | 接受 `expectedVersion,data`，返回 `item.token,expiresIn,recordCount,items`；逐物料记录数、数量、候选名单、是否必须指定接收人 |
| `PUT settings/global` | 分工有变化时增加 `materialReassignment:{previewToken,receivers:{物料UUID:接收人ID}}`。签名凭据有效 600 秒，绑定操作者、设置版本、规则、余额/版本及有效人员；旧请求省略 `materialPurchasers` 保留现有规则 |
| 备料登记 `items[]` | 可选 `purchaserUserId,materialRuleVersion`；新客户端仅在后端声明能力时发送，旧后端仍可办理原登记 |
| BOM 明细 | 返回 `allowedPurchaserUserIds,materialRuleVersion`，用于单人展示与多人选择 |
| `GET purchases/pre-purchases` | 新增 `purchaserUserId` 筛选（支持 `me`）；原 `handlerUserId`、日期、账套、表头条件及旧链接语义保留；返回接收人、分配快照、`assignmentSource`、允许人员与实际 `capabilities` |
| 待制单 CSV | 同一筛选范围，独立输出登记人、采购负责人 |
| `POST purchases/pre-purchases/{id}/transfer` | `operationId,expectedVersion,purchaserUserId,reason`；只移交正的未制单余额，原因必填，操作 ID 幂等 |
| `GET purchases/{id}/cancel-made` | 当前规则版本及释放余额的接收人候选/必选状态 |
| `POST purchases/{id}/cancel-made` | 可选 `receivers,materialRuleVersion`，保留原撤销字段及幂等命令 |

预采购新增 `purchaser_user_id`（索引）和 `purchasing_assignment_snapshot`；`handler_user_id`、创建人、登记记录继续表示原登记信息。采购单新增独立的 `material_purchasing_snapshot`，不纳入原合同内容摘要。

迁移分为 `0087_fixed_material_purchasing`（结构）和 `0088_initialize_material_purchasing`（存量初始化），依赖已有待发布的 `0086`。分离可避免 PostgreSQL 在同一事务回填数据后创建索引时出现 pending trigger events。存量预采购接收人初始化为登记人；已有采购单标记 `legacy`，不创建物料规则、不改变原合同内容或审批签名。

## 并发、幂等与审计

规则保存及所有受影响的采购写入首先锁定公共设置标记，再锁定业务账套/任务及余额/采购单，在事务内重新校验。仓储网络协调继续在短事务外进行。设置保存凭据变化返回 `MATERIAL_REASSIGNMENT_PREVIEW_CHANGED`；登记规则变化返回 `MATERIAL_RULE_CHANGED`。多人未选、非名单、接收人不符、重复登记换人分别返回明确业务错误。

余额制作、移交、取消沿用 `PurchaseMakingCommand`、版本检查及 PostgreSQL 幂等锁。重复请求返回原结果，不重复改派、扣减或制单。分工保存审计和逐余额审计保留前后人员、规则版本、操作者及剩余数量；移交另外记录原因。

## 验证与证据

最终结果及可重复命令见 [验收记录](evidence/material-purchasers-20261118/README.md)。真实 API 验证仅隔离 Auth 目录、产品档案和仓储边界；业务 API、事务、迁移及浏览器操作实际运行，测试数据不写入生产。

截图包含 [设置页 1024](evidence/material-purchasers-20261118/settings-saved-1024.png)、[改派预览 1440](evidence/material-purchasers-20261118/reassignment-1440.png)、[登记选人 1024](evidence/material-purchasers-20261118/registration-1024.png)、[待制单 1440](evidence/material-purchasers-20261118/queue-1440.png)、[余额移交](evidence/material-purchasers-20261118/transfer-1024.png)、[手机回归](evidence/material-purchasers-20261118/mobile-390.png)、[旧后端提示](evidence/material-purchasers-20261118/backend-pending-1440.png)。宽表在内部横向滚动，页面本身无横向溢出。

## 发布边界与后续工作

统一预览已提供当前源码。正式发布须用户确认后，与采购其他待发布修改一起冻结、验证和发布前后端、迁移及两个 worker；期间停写再迁移，避免旧代码在初始化窗口新增业务。不得只更新前端并假定生产已有新限制。

本次构建显式指定 `server.env.docker`，使用新盘上的隔离源码；候选位于 `backups/build-candidates/fixed-material-purchasers-20261118/`，没有替换生产资源。已核对 `findmnt -T backups` 为 `/dev/sda` XFS，UUID `b6a8a116-d267-4755-b300-758729d7750b`。正式发布仍须重新确认挂载，完成数据库、镜像、源码和必要附件备份、健康检查及上线核验。

新分配产生后不要直接反向迁移删除快照字段；优先前滚修复，必要时按发布窗口完整备份恢复。待确认项只有预览业务验收、正式发布及上线验证。保留历史业务、真实分工、其他应用及无关工作树修改。

技术取舍：为确保跨账套改规则与制单一致，当前使用公共标记串行化有关写入，尚未做生产规模并发压测；见 `TECHNICAL_DEBT.md` 的 PM-MAT-001。没有临时放开权限、跳过余额或改变合同计算口径。

## 搜索与添加按钮同行调整

2026-11-18 按界面反馈，桌面物料搜索和“添加物料规则”改为同行：搜索容器占剩余宽度，按钮保持自身宽度。两个独立容器避免禁用提示组件的 `display: contents` 使宽度失效，桌面禁止该工具栏换行；手机继续原布局。

直接在统一预览 Vite 中使用隔离 API 验证，1440×900、1024×768 均同行且页面无横向溢出；选中物料后按钮启用，点击可添加规则；390×844 原设置入口无溢出。[1024 截图](evidence/material-purchasers-toolbar-20261118/toolbar-1024.png)、[1440 截图](evidence/material-purchasers-toolbar-20261118/toolbar-1440.png)、[手机截图](evidence/material-purchasers-toolbar-20261118/toolbar-390.png)及[浏览器记录](evidence/material-purchasers-toolbar-20261118/browser.log)已保留。该浏览器记录末尾的全局无错误断言被预览开发服务 `WebSocket closed without opened.` 热更新连接诊断触发；此前同行、选品、添加和手机断言均已完成，不将整段脚本称为全部通过。

显式生产配置隔离[构建通过](evidence/material-purchasers-toolbar-20261118/build.log)，本次没有增加后端、业务权限或数据更改，也没有新技术债务。仅更新统一预览，未正式发布。
