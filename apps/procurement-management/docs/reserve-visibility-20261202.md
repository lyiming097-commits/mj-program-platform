# 备库及待制单查看范围（2026-12-02）

正式状态更新：2026-12-02 10:51:14（北京时间）已随 `all-pending-20261202-022611` 配套发布采购前后端及worker，后端能力已上线；统一预览继续连接正式API。见[正式发布记录](deployment-procurement-commerce-all-pending-20261202-022611.md)。以下开发阶段记录保留原验证上下文，旧“未发布／待配套”描述由本条替代。

## 生效规则

本次沿用“员工是否可以看到其他员工备库产品”的范围，按当前采购负责人划分，不扩展为全应用业务隔离。

| 角色 | 备库及待制单查看范围 |
| --- | --- |
| 应用管理员、采购主管 | 全部；重叠采购人员角色不会缩小范围 |
| 采购人员 | 当前有效身份负责的记录 |

待制单登记使用 `purchaser_user_id`，已制采购单使用 `buyer_user_id`，备库产品使用逐产品采购分工；未分配的备库申请仍允许申请人查看。余额移交后跟随新负责人，不使用登记人、操作人或姓名作为归属替代。代理按被代理身份计算，组织授权、排除、撤权及系统白名单沿用原规则。

普通非备库任务保持原查看范围；全公司实物库存继续共享。既有独立财务岗位规则保持原契约，不将本轮改动解释为财务授权调整。

## 实现与防绕过

- 后端集中在 `access/reserve_scope.py` 计算范围。待制单与已制单列表、详情、筛选候选和导出先限制对象范围，再应用 URL 筛选；伪造负责人参数不能扩大范围。直接请求他人记录返回 404。
- 制单来源核验、BOM 读取、备库需求、工作台、执行进度、仓储投影和相关生产／装配任务单使用同一范围。混合他人备库产品的整单附件和任务单不向采购人员开放，避免通过整单快照泄露其他产品。
- 保留业务版本、签名、事务、下发占用和幂等约束；只读投影不改变实际执行数量及历史归属。
- `access/me` 和启动能力增加 `features.reserveReadScope`、`capabilities.canViewAllReserves`，权限版本仍为 3；不新增表、字段或迁移。
- 桌面管理员和主管可选择全部／本人负责人；采购人员固定本人。身份、角色及请求变化清除旧列表和选择。手机沿用原布局，服务端权限同样生效。
- 旧后端未声明 `reserveReadScope` 时，采购人员的相关前端读取暂时禁用并提示需要配套后端，避免预览展示未隔离数据。

## 验证

数据库验证使用一次性 PostgreSQL 17.4 容器及 tmpfs 数据目录；浏览器使用隔离 API，未执行生产业务写入。

| 检查 | 结果与证据 |
| --- | --- |
| 备库查看、物料分派与基础权限 | 56 项通过，[日志](evidence/reserve-visibility-20261202/backend-scope-final.log) |
| 混合备库装配任务单及下发状态直读 | 1 项通过，[日志](evidence/reserve-visibility-20261202/backend-sheet-scope.log) |
| 生产任务单编制、下发、幂等和并发 | 21 项通过，[日志](evidence/reserve-visibility-20261202/backend-sheet-regression.log) |
| 前端单元 | 461 项通过，[日志](evidence/reserve-visibility-20261202/frontend-unit-final-complete.log) |
| 浏览器 | 37 个场景通过，包含 1440／1024／768px 和原手机布局，[日志](evidence/reserve-visibility-20261202/browser-final.log) |
| Django 检查 | 无问题 |
| 迁移一致性 | No changes detected，[日志](evidence/reserve-visibility-20261202/migration-check.log) |
| 显式生产配置隔离构建 | 通过，保留既有大分块提示，[日志](evidence/reserve-visibility-20261202/build.log) |
| 源码一致性 | 构建基线中 652 个前端运行文件与现工作区相同；954 个后端 Python 文件与隔离快照相同 |
| 统一预览 | 服务 active，编译模块包含新权限保护；匿名入口 401 |

后端共 78 个不同用例通过，覆盖角色重叠、部门含下级、排除、代理、撤权、旧深链、直接请求、导出、负责人移交、未分配申请、同名员工、备库产品分行和普通任务兼容。浏览器覆盖本人／全部候选、他人 URL、角色降级清理、委外列表及旧后端保护。

截图：[1440px](evidence/reserve-visibility-20261202/personal-scope-1440.png)、[1024px](evidence/reserve-visibility-20261202/personal-scope-1024.png)、[768px](evidence/reserve-visibility-20261202/personal-scope-768.png)。机器汇总见 [verification.json](evidence/reserve-visibility-20261202/verification.json)。

### 既有失败与验证边界

扩展旧三级审批套件仍有 22 个失败断言，涉及主管／管理员与独立财务岗位、重叠角色数组，以及空付款对象校验状态码。恢复本次修改前的权限入口文件后，3 个代表用例复现 6 个相同失败，见[代表基线日志](evidence/reserve-visibility-20261202/backend-baseline-three-level.log)。未为本次只读权限需求修改财务规则或放宽旧测试。

早期整轮的本轮错误（错误执行详情路径、旧 403 预期及旧前端金额控件定位）已修正，最终专项整轮通过。初次与扩展失败日志保留于备份目录。另一次扩大基线复测只恢复了部分文件，混合快照因缺少新上下文属性产生 13 个错误，不能作为完整旧基线证据，未计入通过数。本次不宣称全后端历史套件全绿。

## 交付与待办

[统一前端预览](https://oa.hzmaijie.com:4433/__preview/start?app=procurement-management) 已读取当前工作区。正式后端尚无 `reserveReadScope`，因此采购人员在预览中会看到配套后端提示；完整权限及业务链已在隔离环境验证。真实授权用户的正式会话验证仍待配套上线后完成。

源码快照、修改前首批文件、构建与全部原始日志保存在 `backups/apps/procurement-management/reserve-visibility-20261202-014627/`。写入前已核实四分支 `mj-backups` 存储池。现有库存列及其他待发布工作保留，未切换正式镜像或修改生产数据。

P1 待预览确认后，按采购流程重新冻结全部待发布改动，配套发布前后端及所需 worker，核验真实用户的列表、详情和导出范围；本次未正式发布。无新增业务实现技术债务、临时授权或数据完整性妥协。旧审批测试契约属于既有 P2 验证债务，记录于 `TECHNICAL_DEBT.md`。
