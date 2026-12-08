# 图纸交付 V1 API

浏览器 API 前缀 `/api/design-management`，使用平台认证、同源写保护和代理身份。成功返回 `ok: true`，失败返回 `error`，400 表示输入或业务前置条件无效，403 权限不足，404 不存在或不在可见范围，409 版本或状态冲突，503 目录/文件服务不可用。权限配置沿用脚手架的 revision 与 orgRevision 双版本协议。

## 浏览器接口

| 方法和路径 | 行为 |
| --- | --- |
| GET `/session/` | 有效身份、代理身份、roles、canManageApp、canCoordinate |
| GET `/tasks?q=&status=&orderId=&page=` | 当前可见任务，每页 30 条；订单/项目/客户/产品/设计人员搜索，返回统计；超出范围的页码收敛至最后一页，空列表为第 1 页，以返回的 page 为准 |
| GET `/tasks/{uuid}` | 来源、待确认来源、设计安排、待交付文件、交付版本及最近 100 条操作 |
| PATCH `/tasks/{uuid}` | `{revision, assigneeId?, dueDate?, progressNote?, deliveryNote?}`；人员/日期仅负责人可改 |
| POST `/tasks/{uuid}/start` | `{revision}`；已分配人员的待接单任务转设计中 |
| POST `/tasks/{uuid}/drawings` | multipart：`revision`、`file`；仅设计中任务，单文件 49 MiB、每次交付最多 50 文件 |
| POST `/tasks/{uuid}/drawings/{fileUuid}/remove` | `{revision}`；仅删除待交付文件，成功提交后清理文件 |
| GET `/drawings/{fileUuid}/download` | 验证任务可见范围，流式附件下载，不提供公开 URL |
| POST `/tasks/{uuid}/deliver` | `{revision, note?}`；省略 note 时使用已保存的 deliveryNote，显式空字符串表示不附说明；待交付文件冻结为递增版本，保留来源快照、轮次、交付人 |
| POST `/tasks/{uuid}/complete` | `{revision}`；要求当前轮次已有交付、无待交付文件、无待确认来源变化 |
| POST `/tasks/{uuid}/restart` | `{revision}`；仅已完成可重启，轮次 +1，历史保留，其他系统/任务不变 |
| POST `/tasks/{uuid}/accept-source` | `{revision}`；负责人确认新旧要求；已完成须先重启，有本轮交付则开启新轮次 |
| GET `/directory/designers` | 负责人可读，在职启用且具设计人员权限的有效目录 |
| GET/POST `/permissions` | 管理员配置 admin、coordinator、designer；支持部门、下级、成员及排除 |
| GET `/permissions/directory` | 管理员读取平台组织版本快照 |

任务状态：`pending` 待接单、`in_progress` 设计中、`completed` 已完成。版本冲突不自动重试写入，前端保留输入供人工核对。任务的删除、跨系统自动撤回和 BOM 不在 V1 范围。

图纸上传存储故障返回 503，任务版本、图纸记录和审计一并回滚。删除待交付图纸在数据库提交后清理物理文件；清理故障写入服务错误日志，不把已提交的删除误报为失败。此时残留文件已无下载入口，需管理员按日志定位并清理存储。进度及交付说明保存均记录修改前后值。

## 商务下发与查询

唯一服务端入口：`/api/design-management/internal/commerce`。该精确路径不要求用户令牌，但必须提供 `X-Internal-Service: production-order-new-backend` 和该服务自己的 `X-Internal-Auth-Secret`。每次向 Auth 的 `/api/internal/auth/service/validate` 验证，并同时检查返回的 serviceName、appId 与 ok。浏览器不能用自己的用户会话代替服务凭据。

POST 示例：

```json
{
  "orderId": "稳定订单ID",
  "sourceVersion": "2026-12-01T08:00:00+00:00",
  "userId": "有效商务用户ID",
  "actorId": "实际操作者ID",
  "items": [{
    "lineId": "稳定产品行ID",
    "orderNo": "订单号",
    "projectName": "项目名称",
    "customerName": "客户名称",
    "productName": "定制产品名称",
    "specification": "规格型号",
    "quantity": "132.000",
    "unit": "件",
    "requirements": "产品定制说明",
    "expectedDate": "",
    "salesperson": "业务员姓名快照",
    "commercialOwner": "商务姓名快照",
    "references": "参考说明"
  }]
}
```

一次 1–100 个产品，整个批次事务处理。`sourceVersion` 是商务保存后的带时区更新时间，`lineId` 使用已有稳定 crm_product_line_id（兼容老数据行 UUID）。数量为非负有限十进制字符串。相同版本/相同内容重试返回同一任务；过期版本或同版本不同内容返回 409。新版本内容变化进入 pendingSource，不覆盖已接受的 source；新版本恢复到原要求则清除待确认变化。删除/取消来源产品不隐式删除任务。

GET `?orderId=...` 返回该订单已下发的任务、设计人员、状态、版本数和来源变化标志。服务端不返回图纸文件或公开文件链接，设计人员通过本 App 权限下载。服务摘要用于商务显示状态，不推进订单阶段。

## 已接通的商务发送端

商务发送端已于 2026-12-01 安装并部署到商务 App，代码位于 `production_order_new_api/api/design_bridge.py` 和 `frontend/src/components/OrderDesignBridge.vue`。`integrations/` 保留对应代码，`docs/platform-integration.patch` 仅作历史参考，不应重复应用；其中预览脚本改动已由安装后的 manifest 自动发现机制替代。

- 商务新增 GET/POST `/api/production-order-new/sales-orders/{uuid}/design-tasks`。
- 按现有订单对象范围校验，有权限的负责商务/管理员可下发，不检查其他阶段是否完成。
- 只读取服务端已保存的定制父产品，忽略浏览器伪造的产品及操作人。采用产品备注作为定制要求，数量来自父产品。期望日期/参考说明未有明确来源字段，暂空。
- 下发端锁定订单并校验更新时间。首次接口失败时明确显示不可用；不存在模拟下发成功。
- 首次部署后默认通过 `http://design-management-backend:8000` 通信，可用 `COMMERCE_DESIGN_URL` 覆盖完整接口地址。只使用商务自身现有服务凭据，不共享数据库或复制其他 App Secret。
- 服务凭据、路由、数据库与图纸卷已按 manifest 安装。真实商务服务凭据调用及新设计服务在 Auth 中的注册均已验证；测试未创建生产订单或设计任务。
- 设计后端的允许域名保留生产环境配置，并追加内部服务名 `design-management-backend`。不要通过放宽业务权限或发送浏览器服务凭据解决对接问题。
