# 需求产品归属变更

开发管理用户接口，沿用平台登录、代理身份和现有需求管理权限。仅提供单条操作，不提供批量转换。

```text
POST /api/dev-management/requirements/{id}/change-product
POST /api/dev-management/software-defects/{id}/change-product
```

请求必须携带打开详情时的 `updatedAt`，作为 `expectedUpdatedAt`。自定义目录按树实际类型判断；产品档案按软件产品保存的 `archiveLinks` 精确匹配，任一关联存在即为软件，否则硬件。目录仅匹配相同层级、完整路径的直属需求，具体产品按稳定 ID 匹配，不继承到上下级。调用方不能单独指定需求类别。

自定义目录示例：

```json
{
  "productSource": "custom",
  "customScopeNodeId": 101,
  "productScopeLevel": "customProduct",
  "expectedUpdatedAt": "2026-10-15T10:00:00+08:00",
  "confirmStageReset": false
}
```

`productScopeLevel` 可以省略；提供时必须与节点一致，允许 `customDomain`、`customDirectory`、`customProduct`。只能选择有效目录树和节点。

产品档案示例：

```json
{
  "productSource": "archive",
  "productScopeLevel": "product",
  "productArchiveId": 501,
  "expectedUpdatedAt": "2026-10-15T10:00:00+08:00"
}
```

档案目录级目标沿用已有 `productDomain`、`productCategoryA`、`productCategoryB`，层级为 `productDomain`、`categoryA` 或 `categoryB`。服务端重新验证完整产品目录快照，不接受无效产品或相互冲突的产品来源。

不根据“教学软件系列产品”等名称判定类型。目标档案范围必须有效；已有失效关联仍按其历史身份参与分类，但不能新增失效关联。关联保存及删除会在同一事务内重新归类受影响的需求，保持原档案归属，详见 [档案需求归类](archive-requirement-classification.md)。

成功响应：

```json
{
  "ok": true,
  "kind": "software",
  "id": 202,
  "converted": true,
  "item": { "id": 202, "defectNo": "R-原编号", "stage": "未排期" }
}
```

`item` 为目标类型的完整详情响应，示例仅展示少数字段。`converted` 表示此次操作是否跨类型。同类型更改返回原 ID；往返转换复用对应历史 ID。调用方应移除来源列表旧项，按响应类型打开新详情，并失效关联项目、任务及版本的读取缓存。任务和版本的需求关联通过 `kind: hardware/software` 区分，不能只以数字 ID 判断类型；版本编辑可分别提交 `requirementIds` 和 `softwareDefectIds`，省略某项保留该类型关联。

## 阶段与关联

- 要求 `requirement.edit` 以及对来源需求的完整管理权限。内容编辑权限不能执行此操作。
- 非商城硬件“待审核／已驳回”仅更改归属转软件须额外具备 `requirement.review`，并提交 `confirmStageReset: true`。目标阶段设为“未排期”，不写审核通过记录。其他阶段保持原值。
- 商城需求正常转软件必须已有当前轮“通过”的审核结果，判定与数据统计一致：读取保留的审核结果，或最新审核／重提轮次的真实结果，不以当前需求阶段代替审核结果。待审核、已驳回及结果不明确的记录不能靠 `confirmStageReset: true` 转换，返回 `409 / MALL_REQUIREMENT_REVIEW_REQUIRED`；已驳回须重新提交并审核通过。仅约束商城来源，手机及其他客户端直接调用同样生效。
- 待审核的商城需求可提交 `approveReview: true`，同时审核通过并转软件；此时无需 `confirmStageReset`。先沿用原归属保存编辑字段，再提交转换请求。服务端沿用正常审核的权限、负责人／类型／优先级、执行月份及正式承接项目校验，在同一事务中写入审核、归属转换及全部审计；转换失败不会留下已通过结果。同请求重试不重复审核；普通需求、已审核需求或非转软件目标不能使用此选项。
- 桌面选择软件目录后显示“审核通过后转为软件需求”的紧凑说明区，不再显示商城阶段重置勾选框。待审核商城需求禁用普通“保存”，提供“确认通过并转软件”；切回硬件归属后恢复原按钮。无审核权限时说明须由有权限的人员处理，已驳回时提示重新提交。失败保留草稿；不自动修复历史数据。
- 全部关联项目及任务项目必须至少有一个产品匹配新归属，同时校验项目、任务管理权限。全部关联版本须匹配新归属且可写，四类默认主干独立权限不会被原 App 身份绕过。
- 产品、项目、任务或版本不匹配时拒绝整个操作，不修改关联对象产品、不自动解除关联。版本停用、冻结、删除或产品无法验证时不能迁移关联。
- 需求、附件链接、关联迁移与来源／目标审计保持同一事务。附件目标链接先建立再移除来源链接，不将文件误标为孤立文件。

## 并发和错误

相同来源及完全相同请求重试返回当前转换结果，不重复建立对应需求或创建转换审计。来源已转换、详情时间戳过期、关联在等待锁期间改变、目标编号冲突或历史对应记录被用户删除时返回 `409`；调用方保留草稿并提示重新核对。无完整管理权限或不存在的对象不暴露内容，独立版本权限按既有 `404/403` 契约处理。

常见错误码：

| 状态 | 错误码 | 含义 |
| --- | --- | --- |
| 409 | `REQUIREMENT_PRODUCT_CHANGE_CONFLICT` | 来源或关联已变化 |
| 409 | `REQUIREMENT_PRODUCT_RELATION_CONFLICT` | 新归属不匹配已有关联 |
| 403/409 | `REQUIREMENT_STAGE_RESET_CONFIRMATION_REQUIRED` | 缺审核权限或缺阶段确认 |
| 409 | `MALL_REQUIREMENT_REVIEW_REQUIRED` | 商城需求当前轮尚未审核通过，不能直接转软件 |
| 409 | `REQUIREMENT_NUMBER_CONFLICT` | 目标类型已有相同编号 |
| 409 | `REQUIREMENT_COUNTERPART_DELETED` | 历史对应需求已删除 |
| 409 | `REQUIREMENT_VERSION_READ_ONLY` | 关联版本只读 |

## 商城兼容与应用

商城内部接口继续使用原硬件 ID 和原产品范围验证调用方，转换不会授予其他原产品的访问权。已转换记录额外返回当前需求类型及 ID，详情、状态与附件解析到当前记录；转换成软件后不可通过商城重新提交或绕过待审核附件上传限制。商城删除操作删除当前有效记录。统计按原提议计一次，以当前有效需求阶段筛选，保留真实审核结果和原审核历史；仅转换不补写审核结果，明确确认通过的转换会同步更新统计、通过数量和 Excel。

历史数据仅对业务方确认已通过的记录逐条修复，不将所有“未排期”视为通过。先备份数据库，再执行 `python manage.py repair_mall_transfer_review --requirement-id <原硬件ID> --conversion-audit-id <转换审计ID> --reason '<确认依据>'` 预演；核对后加 `--apply`。命令锁定逻辑身份及两侧记录，核对转换日志、当前有效记录和未变化的审核结果。它只修正保存的审核结果，并以当前时间、“系统修复”身份新增审核日志，记录原转换日志及修复原因，不伪造历史审核人或时间，不修改当前软件阶段、需求内容或原日志。重复执行不会重复写入，审计失败则回滚。

`0067_requirement_product_transfer`、`0068_requirement_transfer_origin_scope` 为结构迁移，不自动转换历史需求，不在 GET 时创建逻辑身份。正式环境须先应用迁移并更新后端，再更新前端；代码验证不会自动执行正式迁移、重建容器或部署。

## 验证记录（2026-10-15）

- 完整后端：567 项，成功，16 项按运行环境跳过；隔离 PostgreSQL 专项 17 项全部通过，覆盖首次并发转换、旧请求重试与反向转换并发、独立主干权限及数据库约束。测试容器已清理，未操作正式数据库。
- 完整前端：662 项通过；归属变更浏览器专项 6 项通过，覆盖 1440、1024、768、767、390px、双向转换、阶段确认、失败重试、草稿保护和焦点恢复。
- Node 22 生产构建通过；Django system check、迁移一致性检查及 App 差异空白检查通过。构建使用临时输出目录，未覆盖运行中静态文件。
- 公共遮罩浏览器回归 9 项通过。全仓遮罩静态扫描识别开发管理的公共绑定正常，但因其他 App 的既有问题失败：`apps/task-management/frontend/src/components/MindMapNode.vue:1451` 仍有直接事件关闭遮罩；本次未修改该文件。
