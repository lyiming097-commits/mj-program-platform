# 车间生产表单原型补齐

2026-11-05。范围为采购任务执行详情 → 备料 → 车间生产的桌面弹窗，不部署。

[原型截图](evidence/workshop-production-form/prototype.png)。原型基准：浏览器实际运行 `采购订单管理资料/迈杰采购订单管理系统-V2.3.html` 的最终内嵌页面及数量计划、委外补丁，而非早期函数。

| 原型内容 | 当前实现与数据来源 |
| --- | --- |
| 零部件名称、编码、定制标识、BOM用量、工艺和库存 | BOM拆料行、产品定制标识、已同步产品档案物料的 `workshopProcess`；已下发时显示实际生产车间 |
| BOM数量、备库数量、建议生产数量、完成数、剩余数量 | 建议生产数为BOM需求加额外备库，使用六位小数；完成数来自车间执行或委外合格入库，库存仅供查看 |
| 生产进度、执行状态 | 真实生产单、车间任务、报工、交接、返工轮次；进度窗口按生产单/生产行匹配，避免同编码不同产品或拆单串行 |
| 委外合同 | 沿用真实合同制作入口；供应商、加工单价、要求到货时间可编辑并保存，已提交记录按原有规则锁定 |
| 完成过程数据记录 | 默认展开报工与交接/返工历史，展示时间、车间、工序、人员、数量、轮次和备注；多车间完成量不重复相加 |
| 图纸、负责人、备注、催办 | 图纸窗口读取该生产单附件；来源单附件单独标注，未关联图纸时明确为空；负责人及催办复用既有Auth目录与真实接口 |
| 历史执行登记、附件 | 编辑历史仍显示生产清单；附件从创建及更新登记记录读取，不依赖聊天列表；保留未保存保护与失败重试 |

原型使用静态示例BOM，将未配置车间的材料按委外展示；当前应用使用真实供货方式，仅自制及委外叶子项进入车间生产，外购件由零部件采购办理。不会为凑齐原型行数将真实外购物料转成委外，也不会补造演示完成数。

新增桌面组件 `TaskFlowProductionForm`、`TaskFlowProductionRow`，手机继续使用原入口和布局。无需数据库结构变更。工艺数据通过现有同步档案读取，不新增远程请求。

验证入口：

- `frontend/tests/production-preparation.test.js`：数量精度、跨产品/拆单隔离、返工与委外状态。
- `frontend/tests/production-preparation.integration.test.mjs`：真实Django API上传附件、生产和委外生成、历史更正、刷新回显、图纸和进度子窗口、报工返工；1440×900、1024×768及390×844截图。
- `business_tests.test_production_preparation`：工艺投影、报工交接历史、多车间完成量、执行登记附件独立于聊天。
- 后端相关回归：`test_task_flow_alignment`、`test_bom_inventory`、`test_node_chat`、`test_workshops`；前端构建与合同父表单回归。

验收使用临时SQLite数据库、临时附件目录和隔离Auth快照，服务退出自动清理。截图见 [1440顶部](evidence/workshop-production-form/desktop-1440-top.png)、[1440底部](evidence/workshop-production-form/desktop-1440-bottom.png)、[1024](evidence/workshop-production-form/desktop-1024-top.png)、[返工](evidence/workshop-production-form/rework-history.png)。本轮未验收生产PostgreSQL迁移；无新增模型或迁移。

本次结果：Django `check` 通过；上述后端五个模块共63项测试通过；前端数量与状态3项测试通过；生产表单2项真实API浏览器场景和合同父表单2项回归通过；`npm run build` 通过（保留现有大包体积提示）。
