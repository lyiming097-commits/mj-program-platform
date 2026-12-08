# 模板合并版本

拖动模板名称前的手柄，靠近目标行上沿/下沿仍为排序，移到分类标题为转移分类，移到同业务类型模板行中间为合并版本。合并前必须填写合并后的模板名称（去除首尾空格后为 1–200 字）并确认，失败或取消保留原列表；公司模板只允许商城管理员、项目管理员维护，个人模板只允许本人维护。公司/个人模板、产品/项目销售不互相合并。

合并设置 `SolutionTemplate.variant_group`（可空 UUID）和独立的 `variant_group_name`，原模板 ID、名称、正文、报价、个人工作草稿和内容更新时间保留。列表和简介标题显示合并名称，版本选框保留各原模板名称，选择不同版本不会改掉合并名称。允许继续叠入其它模板/合并组，最多 50 个版本，组内不嵌套；再次合并时可修改整组名称。合并后的分类和位置采用目标行，原分类的其它模板保持不变。

桌面列表以一行展示一组，标注版本数。悬浮简介将 `main_equipment` 按换行拆分，用公共设备行作为对齐锚点；不同行提供下拉框，缺少设备的版本显示“不配置此设备”。选择某设备切换到包含该选项的实际模板，其它差异设备、适用场景及产品条数同步切换，不组合出新模板。多个版本在某行使用相同设备时保留当前版本，或选取该设备对应的第一个版本；上方“当前版本”也可直接选择具体版本，适用于简介相同或未填写简介的模板。

简介的编辑入口、模板查看、删除和拆分始终针对当前选中的真实模板。拖动合并组时整组排序/移类，不能插到另一组合并版本内部。在简介编辑器单独修改某版本分类时，该版本自动拆出，避免跨分类隐形分组。删除某版本后，其余版本仍能使用；只剩一个时不再显示版本切换控件。手机列表保持原形式，每个真实版本仍分别可见。

列表接口仍返回扁平版本列表，每个对象增加 `variant_group_id`（字符串或 `null`）和 `variant_group_name`（独立模板为空），不包含额外的完整产品快照。现有方案创建、复制和教室导入接口继续使用选中的真实 `template_id`，数据逻辑不变；没有其它系统接口或 CRM 口径变化。

合并接口：`POST /api/maijie-mall/solution-templates/{source_id}/merge`：

```json
{
  "target_template_id": 12,
  "group_name": "单班教室",
  "source_category_id": 1,
  "source_group_id": null,
  "target_category_id": 1,
  "target_group_id": null
}
```

成功返回 `variant_group_id`，前端重新读取列表。分类/分组快照不一致返回 `409 TEMPLATE_GROUP_CONFLICT`，不盲目重试。权限与可视范围由后端独立校验；分类和模板加锁，与原拖拽排序保持相同加锁顺序。

模板查询预加载的关联可以为空，PostgreSQL 行锁使用 `select_for_update(of=("self",))`，只锁模板本表，避免对外连接的可空侧加锁导致合并/拆分失败。此模块须使用隔离的 PostgreSQL 测试库运行 `test_template_variants`、`test_template_moves`、`test_template_categories` 和 `test_solution_templates`；SQLite 测试不能覆盖 PostgreSQL 的锁行为。

拆分接口：`POST /api/maijie-mall/solution-templates/{template_id}/ungroup`，携带 `source_category_id` 和 `source_group_id`。只拆出当前版本；两版本组拆分后均恢复独立状态。

原 `POST .../{template_id}/move` 增加可选 `source_group_id`，移动合并组时必传；响应增加 `templates`（已移动的所有版本），原有 `template`、`category_id`、`ordered_ids` 保留。排序不覆盖筛选隐藏的模板，也不改变内容时间和工作草稿。
