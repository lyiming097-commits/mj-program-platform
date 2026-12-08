# 旧原型开发数据补齐

`seed_procurement_full_cycle` 只准备独立闭环账套，不修复 V2.3 的 62 张旧订单。旧订单的 142 条产品明细缺系列，其中 98 条没有物料关联；原型人员 ID 不在当前 Auth 员工目录，系列表上的旧默认负责人也没有进入审批实际读取的公共采购分工。

`repair_procurement_prototype_data` 专门修复采购库中的这些关联，保留原订单号、客户、数量、交期、产品名称、人工备注和已接收状态。产品档案、Auth、仓储都只经正式 API 读取；不创建跨 App 模拟记录或仓储事实。

## 使用

只允许 `DEBUG=True`。默认读取当前权威目录并完整执行修复与检查，然后回滚；`--apply` 才写开发库：

```bash
docker exec -e WAIT_FOR_DB=0 -e RUN_MIGRATIONS=0 \
  mj_procurement_management_backend /entrypoint.sh \
  python manage.py repair_procurement_prototype_data

docker exec -e WAIT_FOR_DB=0 -e RUN_MIGRATIONS=0 \
  mj_procurement_management_backend /entrypoint.sh \
  python manage.py repair_procurement_prototype_data --apply
```

默认使用闭环案例相同的现有人员，销售人员为 `demo-user-hemin`；支持 `--purchaser-user-id`、`--handler-user-id`、`--manager-user-id`、`--finance-user-id`、`--production-user-id`、`--sales-user-id`。按原型职责映射到这些现有员工，在采购 App 内补充岗位规则，不更改 Auth 员工和组织。账套公司名称须与 Auth 主体目录唯一匹配。

修复同步公共系列采购分工，保留其他设置及有效人工配置。原型编码 `9.1.12.0202`、`9.1.12.0267`、`9.1.10.0081` 分别采用采购的智能讲台、讲台配件、智能白板系列；其余没有明确分类的样例进入明确标注为开发模拟的原型系列。这是采购职责分类，不代表已匹配产品档案。

已有审批签名、审批人和历史接收人不重写。接收前来源或分工变化时新增待审批轮次；已接收订单保持状态。任务版本递增，使过期页面必须刷新，且不继续把旧原型展示快照当作当前事实。重复执行不覆盖人工修改，不重复新增审批；身份冲突、人员停用或 BOM 物料同步阻断会整批回滚。

## 数据边界

补齐审批必需的采购资料不等于补齐真实 BOM。当前 92 种样例编码只有 2 种与产品档案精确匹配，合计 101 个 BOM 节点。它们的 63 种物料通过现有同步写入采购库；不把旧简化模拟 BOM 写回产品档案。

其余 90 种样例编码没有对应产品，包括旧白板编码 `9.1.10.0081`。命令在 `unmatchedProducts` 明确返回编码、名称、单位、供给方式，不能凭近似名称换绑另一个产品。电子讲台旧销售明细单位“套”与档案“台”不同，列入 `unitDifferences` 并保留原销售单位，不自动换算数量。

这些旧订单可以进行接单审批和接收，但没有真实 BOM 的自制品仍不能据此完成拆料。完整采购内部流程使用 [闭环联调案例](full-cycle-development-data.md)。真实仓储联动仍需独立配置与实际收发回执，不使用采购侧伪造的实账。

## 验证

```bash
python manage.py test \
  procurement_management_api.business_tests.test_current_development_data \
  procurement_management_api.business_tests.test_development_data \
  procurement_management_api.business_tests.test_intake_alignment --noinput

# 在 frontend/ 运行；真实登录后只读，不提交审批
node tests/live-prototype-intake-data.mjs
```

后端覆盖预演无残留、原单可审批、公共设置保留、历史保留、重复执行、其他账套隔离、人工改绑阻断、物料身份冲突回滚、停用员工与非开发环境禁止。浏览器检查 `MJ-2026-09-017` 三个系列、负责人、审批按钮、刷新及 1440/1024 宽度，截图保存于 `/tmp/procurement-prototype-intake-{1440,1024}.png`。

## 2026-11-04 开发库结果

已预演回滚并实际应用：62 张订单、142 条产品明细均完成物料与系列关联；当前采购分工、整单负责人及账套主体不再使用 `prototype:*` 占位 ID。首次新增同步 62 种真实 BOM 物料，1 种复用既有同步记录。再次应用 `pendingLinks=0`、`repairedRecords=0`，63 种物料全部 unchanged。

22 项隔离 PostgreSQL 测试通过；`check` 和 `makemigrations --check --dry-run` 通过。真实 `18081` 浏览器验证原订单三个系列与默认采购负责人、审批按钮可用、刷新以及 1440×900/1024×768 无页面横向溢出，无采购接口失败或浏览器异常；未提交审批。

精确编码核对仍未匹配的 90 种原型产品、销售单位差异及结构化结果见 [本次数据报告](prototype-data-repair-report.json)。这部分不计入真实 BOM 已就绪的产品。
