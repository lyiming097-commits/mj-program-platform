# 采购本地销售任务单创建移除

2026-12-03 开发完成，并于2026-12-03 12:54:57（北京时间）随 `all-pending-20261203-041542` 正式发布。统一预览和生产已使用配套后端，历史清理继续暂停。

## 已完成

- 删除“新建销售任务单”入口及专用表单、识别交互、人员字段、草稿工具、请求分支、创建后的刷新和跳转状态、样式、专用语料脚本及退役测试。
- 删除 `POST /demands/recognize-sales`、`POST /demands/from-sales`、`POST /demands/from-sales-upload` 的路由、视图、输入结构及创建、识别、PDF解析和校验服务。配套后端发布后，旧路径返回404。
- 快照协议、分发和维护命令不再接受 `sales`。混合批次在任何业务写入前整体拒绝，默认预览和 `--apply` 均返回“销售来源须通过商务 App 正式流转接入”，原销售导入记录不改写、不删除。
- 通用需求服务只接受内部需求、备库和采购需求，拒绝直接传入销售类型；系统白名单、管理员也没有本地销售创建例外。销售来源维护提示改为在商务 App 修改并正式发布。
- 商务 V1 接入、稳定行映射、修订、退回重提、主动同步、接单审批、负责人可见性和改派接收继续使用现有服务。
- 历史单号、来源、产品、原件、识别页码、附页及审计保留。将原件展示样式移至来源详情组件，直接打开历史详情不再依赖已经删除的上传表单样式。
- 共用文档解码/OCR及产品匹配保留，分别供发票识别及商务正式接入使用。既有 `catalogs/items?salesProducts=true` 是只读产品目录能力，保留外部契约；前端已删除仅本地销售表单使用的分支。

## 测试及开发数据

业务回归改用商务 V1 发布夹具和真实 `apply_release`，不重新开放本地创建接口。环回测试服务中的夹具端点只存在于独立测试脚本，不加入生产 URL 或中间件。

开发工具继续受原 DEBUG 检查保护，并要求产品具有正式同步身份；不再通过旧销售快照创建。独立模拟账套使用独立开发主体标识，保留真实主体资料快照，避免影响正式公司映射。新开发记录按商务来源身份读取，旧开发记录保留原主键读取兼容；专属清理清单纳入相应商务子记录，保留共享引用保护。

## 验证与证据

- 前端463项单元测试通过。
- 768、1024、1440px专项浏览器共3项通过，覆盖各岗位无本地创建入口、刷新、历史页码和附页、原件展示及下载链接。截图见 [桌面证据](evidence/retired-sales-creation-20261203/)。
- 原有真实HTTP接收回归首轮4项通过；迁移夹具后补充操作号，销售产品改派专项复验通过，共覆盖5个场景。
- 最终58项 PostgreSQL 专项全部通过，Django检查、迁移一致性及完整增量迁移均通过。结果见[执行摘要](evidence/retired-sales-creation-20261203/verification.json)。使用独立临时 PostgreSQL 实例，涵盖入口关闭、导入整批拒绝、商务修订/退回重提/主动同步、产品身份及负责人隔离、历史附件实际下载、开发保护，以及发票XML、PDF文字和本地图片OCR。
- 隔离源码使用 `python3 scripts/frontend-release.py build --app procurement-management --env-file server.env.docker --source-root <隔离源码根>` 构建成功。最终JS不含退役入口、创建请求及识别方法；未复制正式环境或Secret到前端。构建仍有既有公共分块大小提醒。
- 后端Python语法检查及 `git diff --check` 通过。无本轮数据库结构迁移。

扩展的77项回归有73项通过，4项旧断言失败；将对应需求服务恢复为本轮修改前内容后，同样4项失败，未改变业务规则迎合旧断言。详情见[基线复验](evidence/retired-sales-creation-20261203/baseline-existing-failures.log)：

1. `test_failed_demand_rolls_back_aggregate_and_audit`：旧用例假设初始审计数为零。
2. `test_failure_after_aggregate_creation_rolls_back_all_rows`：同样假设没有初始化审计。
3. `test_mixed_full_lifecycle_requires_both_delivery_branches_and_finance`：旧用例用非财务身份调用发票核验。
4. `test_only_direct_lines_accept_direct_purchase_and_product_nodes_reject_auxiliary`：已退役动作实际返回404，旧断言仍要求409。

以上沿用现有 `PM-TEST-003`，不代表全仓旧测试全绿。

## 预览与正式发布

[统一前端预览](https://oa.hzmaijie.com:4433/__preview/start?app=procurement-management)。匿名访问返回401；预览保留正式权限，隔离数据用于全部新增写入验收，未使用正式账号创建测试订单。

采购前端、后端和5个worker已配套正式发布。三个旧路径在正式路由中返回404，历史单据和商务接入继续可用。发布前完成存储池核验和完整备份，核验见[正式发布记录](deployment-all-pending-20261203-041542.md)。

本次无新增业务技术债务或临时权限/数据妥协。本轮开发及正式发布步骤已完成；既有旧测试维护和公共分块提醒继续按P2跟踪。
