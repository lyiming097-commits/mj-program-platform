# 生产任务单 Excel 导出

`GET /api/production-scheduling/workshops/aps/production-sheets/{kind}/{id}/export`

- `kind`：`production`（制造单）或 `assembly`（装配单）；`id` 为任务列表／详情返回的稳定单据 ID。
- 校验当前有效身份、生产排程白名单及与详情相同的单据访问范围。未登录返回 401，无业务资格返回 403，不存在、未下达、已全部撤回或不可见的单据返回 404。
- 返回整张单的全部有效明细，不接收明细勾选范围或草案投影。采购来单跨接收批次合并，仅包含生产端已接收且 `active=true` 的明细；无工艺和无执行任务的来单同样可导出。
- 本地制造单及装配单读取保存的冻结单头、明细和装配规格快照。采购来单读取本 App 持有的冻结载荷，不调用采购、产品、库存或工艺接口。
- 单据定位、单头和明细在同一个只读一致性事务内读取；PostgreSQL 使用 `REPEATABLE READ READ ONLY`。事务结束后从已经物化的字典生成文件。

成功响应：

```http
Content-Type: application/vnd.openxmlformats-officedocument.spreadsheetml.sheet
Content-Disposition: attachment; filename=production-task.xlsx; filename*=UTF-8''...
Cache-Control: private, no-store
```

文件名为 `生产任务单-车间-任务单号.xlsx`。复用现有钣金、木工、装配及电子模板和生成器；单头包含单号、合同、订单、日期、组长、编制人、类型、用途及说明；明细包含层次、货品编码、品名、型号、单位、数量、到料／预计齐料日期、`SCRW…` 编号、产品交期和备注。日期缺失留空，不推断齐料状态，不附加实时库存。

数量保留六位小数；超过 Excel 15 位有效数字时按精确文本存储。日期使用 `yyyy/m/d`，文本换行，业务文本强制写入字符串单元格，避免公式执行。

旧的制造单 `workshops/production-sheets/{id}/export` 和装配单 `assembly/sheets/{id}/export` 保持原有行为，无数据库迁移。新接口尚未正式发布时，预览前端会在详情固定错误区提示“导出接口尚未就绪或任务单已无法查看，请在配套后端更新后重试”。
