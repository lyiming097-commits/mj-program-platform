# 登记个人垫付：桌面与凭证归档

> 发布更新：本专项已随 `all-pending-20261126-054105` 配套正式上线；后文“未发布／旧后端待更新”保留为开发阶段记录。当前状态及验证边界见[正式发布记录](deployment-all-pending-20261126-054105.md)。

本次只更新统一前端预览，未部署正式后端、执行生产迁移或写入生产业务数据。预览入口：https://oa.hzmaijie.com:4433/__preview/start?app=procurement-management 。生产尚未支持 `employeeAdvanceUpload` 时，弹窗明确显示“后端待发布”，禁用新流程保存。

## 实现

桌面登记个人垫付拆为 `AdvanceDialog.vue`，复用 BusinessDialog、副标题插槽、Auth 员工目录、字段校验及工作区未保存保护。弹窗最大 1120px，保留两侧 24px，固定标题和操作区，正文独立滚动。字段按人／日期、金额／账户、开户行／原服务商排列，说明与凭证通栏。当前业务人员及上海时区当天为默认值，单据、供应商与余额均从最新授权来源读取，没有写入演示资料。

支付凭证直接从本地多选，列表保留文件名及移除。文件输入的必填校验读取实际已选文件数组，避免重置原生输入框后误报未上传；必填星号与错误说明留在各自字段内。读取和保存时禁用相关控件并提供原因。失败不清空草稿或文件，修改命令内容才更新操作 ID。

垫付账户及开户行均可空。报销来源带入原值和凭证；报销时允许修改，申请保存自己的账户快照，原垫付事实保持原值。报销办理可查看垫付凭证，财务交接包包含相应附件。修正结算详情和报销材料原件链接，使用现有鉴权附件端点；WebP 纳入安全图片内联查看范围。

## API 和数据

`POST /api/procurement-management/settlement/advances` 新增 multipart：

- `payload`：一份 JSON，包含 `flowVersion: 3`、`operationId`、`expectedVersion`、`ledgerId`、`purchaseOrderId` 或 `expenseId`、`employeeUserId`、字符串金额 `amount`、`paidDate`，以及可选 `bankAccount`、`bankName`、`note`。
- `files`：重复文件字段，1—10 个，支持 PDF、PNG、JPG、JPEG、WebP，总计不超过 48MiB，并遵守现有单文件附件上限。服务端检查扩展名、文件头、实际长度及 SHA-256。
- 上传流程不接受 `voucher` 或 `attachmentId`，不生成银行凭证号。旧 JSON 仍要求真实凭证号及来源附件，继续兼容。

新增 `EmployeeAdvance.bank_account/bank_name`，凭证号允许空值，`advance_voucher_unique` 仅对非空值生效。迁移为 `0116_employee_advance_pending_fields`，依赖当前工作树已有的 `0115_payment_form_materials`。历史凭证号、金额、来源快照保留，账户初始为空。

附件归档对象为 `employee-advance`，只随登记原子写入，普通附件接口不能单独追加或替换。查询与下载继续独立核对结算权限、账套及真实对象关联；旧数据回读来源快照指定的原附件。详情、报销来源和材料快照返回凭证信息。

调用复用账套锁、来源锁、来源版本和 SettlementCommand。幂等摘要包含文件名、实际大小、MIME 及文件内容摘要。文件归档后复核存储摘要；任一文件或数据库步骤失败，数据库回滚并清理本次磁盘文件。并发注册先锁同一账套，不能超占来源余额。

## 验证记录

隔离 PostgreSQL 位于本机专用容器 `mj-employee-advance-verify-20261126` 的 55473 端口。浏览器夹具仅允许明确的本地测试数据库组合，使用真实 Django API、存储和业务校验，组织及登录为隔离夹具，不代表生产真实用户会话验收。没有重置其他已有结算测试库。

- 完整结算回归 66 项通过；新增代码后，最终隔离源码垫付专项 10 项通过：三类来源、余额及报销、账户冻结、真实五类格式、多文件、旧 JSON、非空凭证约束、文件幂等、回滚清理、无权操作、过期版本、并发重试及余额竞争、迁移保留历史。
- 前端金额／日期／文件校验单元 2 项通过，既有结算领域单元 6 项通过；共享遮罩浏览器回归 9 项通过。
- 1440×900、1024×768 使用显式生产配置生成的隔离构建验收；截图及尺寸证据位于 [evidence/employee-advance-20261126](evidence/employee-advance-20261126/)。最终浏览器结果见同目录 `browser.log` 和 `real-chain.json`。
- Django check、迁移一致性检查及显式 `server.env.docker` 隔离构建通过。构建保留既有大分块提醒。
- 全量前端单元首次运行 442 项中 441 项通过，剩余禁用提示扫描指向同时存在的其他未发布 `PaymentTicketDialog.vue` 修改；本次 `AdvanceDialog.vue` 的扫描缺项已全部修复。全仓遮罩静态扫描仍报告费用 App 和原型 App 的既有问题，采购共用弹窗继续使用标准指令，不将此称作全仓通过。

复验入口：`frontend/tests/employee-advance.integration.test.mjs`、`frontend/tests/employee-advance.test.js`、`business_tests/test_employee_advances.py`。浏览器指定可用的 `CHROMIUM_PATH`，可用 `PROCUREMENT_V3_TEST_DIST` 指向隔离构建。运行数据库迁移、重置夹具时只使用专用隔离库。

隔离源码、构建和任务前快照保存在新盘 `backups/apps/procurement-management/employee-advance-20261126-022512/`；写入前已确认 XFS UUID 与 `/dev/sda` 挂载符合平台备份要求。没有复制生产 Secret 到前端。统一预览已验证可读取新模块及能力保护。

## 未完成和后续

本轮无临时业务妥协，没有延后权限、金额、事务或幂等保护。正式发布、生产迁移及真实授权用户／代理验收按用户要求保留到预览确认后。手机布局和入口不调整；共享后端保持旧 JSON 兼容。全量前端静态检查中的其他未发布付款表单缺项单独保留，不覆盖用户其他修改。
