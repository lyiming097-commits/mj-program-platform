# 完整移除上传供应商合同

2026-11-20，删除备料成品、零部件逐项及供应商分组的上传入口，删除合同编辑中的上传／更换原件入口；专用抽屉、校对、草稿状态、请求命令、样式、后端识别器与上传服务一并清理。

## 接口及历史边界

删除 `purchases/recognize-supplier-contract`、`tasks/{id}/flow/preparation/from-supplier-contract`、`purchases/{id}/supplier-contract` 三个路由，新版后端返回 404。备料完成后的原件安装及新来源检查挂接已移除。通用输入继续严格校验；内部执行拒绝未完成的旧上传数据，已完成历史命令仍可读取原幂等结果。预留恢复继续按原状态确认或补偿，不重新生成采购业务。

历史采购单、附件原件、合同版本、来源快照、审批签名、审计和 `SupplierContractCommand` 记录继续保留。相关模型、历史迁移、数据库约束及读取逻辑有真实历史用途，不视为废弃上传实现。本次没有删除业务数据或新增迁移。

原件查看样式拆分至 `contract-original.css`，继续使用共享抽屉。附件存储、普通采购、预采购、系统合同生成与销售任务单本地 OCR 保留原能力；未添加替代上传入口。

## 验证

测试使用隔离数据库、附件目录和身份目录，不写生产数据。删除专用上传测试，历史原件由独立数据夹具构造，不通过退役上传接口生成。

| 验证 | 结果 | 证据 |
| --- | --- | --- |
| PostgreSQL 17.4 隔离回归 | 95 项通过：接口 404、通用输入拒绝旧字段、旧命令防误执行及幂等重放、历史版本／原件读取和权限、审批下单、不可变与跨账套约束、库存预留恢复；同时覆盖普通采购、预采购、固定物料分工、仓储保护及真实销售 PDF／本地 OCR | `backend-postgres-final.log`、`run-postgres-final.py` |
| 前端单元 | 389 项通过 | `frontend-unit.log` |
| 历史原件及成品采购浏览器 | 编辑与详情各在 1440×900、1024×768 验证当前原件查看、当前及 V1 原件字节／文件名下载，无上传请求；成品采购保留附件、键盘及取消后继续编辑的草稿，共 5 项通过 | `browser-verified.log` |
| 零部件登记浏览器 | 1440×900、1024×768 均无上传入口和请求，保留表头筛选、物料选择及正常登记操作；补齐异步按钮等待后单项通过，专项共 6 项分批通过 | `browser-parts-final.log` |
| 既有采购详情浏览器 | 12 项分批通过；首次嵌套撤销夹具启动超时，单项复测通过，未调整业务保护 | `dialog-regression.log`、`dialog-retry.log` |
| Django 检查与迁移一致性 | 系统检查无问题；`makemigrations --check --dry-run` 无变化；本次没有新增迁移 | 隔离源码检查 |
| 正式配置隔离构建 | 显式 `server.env.docker` 构建通过，未替换正式产物；保留现有大包体积提示 | `build-final.log`、`dist-final/` |
| 统一预览 | 健康检查通过；更新后的采购 Vue 模块及独立原件样式返回 200 | 预览服务及源码模块检查 |

相关测试入口：`frontend/tests/historical-contracts.integration.test.mjs` 与后端 `business_tests/test_supplier_contract_retirement.py`。后者包括独立事务恢复测试，保证旧上传预留只确认／补偿，不重放已经删除的采购写入。

首次扩展后端运行并非全部通过。4 项旧直接采购用例仍通过合同编辑接口修改采购单字段，被现行 `PURCHASE_DOCUMENT_READONLY` 拒绝；已在修改前业务源码上复现。另 2 项采购单新夹具直接修改来源字段，触发现行数据库来源约束，单独核对并记录，不放宽业务校验或算作通过。原始失败日志 `backend-postgres.log` 继续保留；本次 95 项通过结果仅对应表中列明的模块。

修改前源码对照记录位于 `backend-baseline.log`；后加入的 2 项供货核验测试使用同期测试文件、修改前业务实现补充核对，记录在 `backend-baseline-documents.log`：一项同样触发来源约束，另一项在旧实现中因缺少同期供货校验而更早失败，不能据此声称两项失败完全等价。相关测试维护继续归入现有 PM-TEST-003，本轮没有放宽权限或业务完整性检查。

初次历史浏览器测试中的旧路由、版本顺序及登记文案定位已按实际界面修正；原始失败日志保留，未用模拟下载代替历史原件。所有日志位于下述任务备份目录。

成功截图：[合同操作 1440](evidence/remove-supplier-upload-20261120/contract-actions-detail-1440.png)、[合同操作 1024](evidence/remove-supplier-upload-20261120/contract-actions-detail-1024.png)、[历史原件](evidence/remove-supplier-upload-20261120/historical-original-detail-1024.png)、[成品采购](evidence/remove-supplier-upload-20261120/finished-1440.png)、[零部件登记 1440](evidence/remove-supplier-upload-20261120/preparation-1440.png)、[零部件登记 1024](evidence/remove-supplier-upload-20261120/preparation-1024.png)。

## 待办及技术债务

本次功能实现已完成，未新增业务技术债务或临时兼容绕过。历史模型、约束和读取能力按要求保留；现有回归夹具维护问题已记录到 `TECHNICAL_DEBT.md`（P2），扩展失败不计作通过。剩余工作为用户确认后的统一正式发布及线上验证（P1）；本次没有执行生产迁移、写入业务数据或替换生产镜像。

## 交付

修改前源码、冻结源码、产物及日志位于 `backups/apps/procurement-management/remove-supplier-upload-20261120-014700/`；写入前已核实 `/dev/sda`、XFS、UUID `b6a8a116-d267-4755-b300-758729d7750b`。保留工作树中的无关修改。

仅更新[统一前端预览](https://oa.hzmaijie.com:4433/__preview/start?app=procurement-management)，本次不正式部署。预览连接生产 API，入口移除立即可见；正式环境接口关闭须配套后端统一发布。
