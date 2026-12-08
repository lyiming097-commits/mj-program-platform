# 临时产品转正：产品档案对接 API

> 兼容说明：本文记录的是早期“产品档案拉取申请并回调审核结果”的接口，现有接口暂时保留给旧调用方，但不再是当前转正主流程。当前流程由商城商品审核页审批；审核通过后，商城直接调用产品档案 `/api/internal/product-catalog/products/` 创建正式产品，再把返回的产品档案 ID 写回本申请记录。

本文定义迈杰商城向产品档案交付临时产品转正申请，以及产品档案回传审核决定的内部接口合同。当前接口版本为 `v1`。

## 1. 职责边界

新流程为：

1. 用户在商城录入临时产品并提交转正申请。
2. 商城生成申请 UUID、修订号和不可变的提交快照。
3. 产品档案读取申请中的完整产品资料、图片和全部产品参数，并在产品档案模块内完成审核。
4. 审核通过时，产品档案在同一个事务中原子创建真实产品及其参数，再把产品档案产品 ID 回传商城。
5. 商城只记录审核结果和外部产品 ID，不创建商城 `Product`，也不创建或激活商城分类。
6. 正式产品通过既有的产品档案目录同步进入商城。

产品档案是正式产品和产品分类的唯一事实来源。商城不再负责正式产品审核、正式产品维护或新分类转正。

## 2. 基址和调用方

内部 API 基址：

```text
/api/internal/maijie-mall/v1
```

当前只允许以下服务调用：

```text
product-archive-backend
```

Docker 网络内可使用：

```text
http://maijie-mall-backend:8000/api/internal/maijie-mall/v1
```

这些接口只能由服务端调用。浏览器不能直接调用，产品档案也不能直连商城数据库或读取商城容器文件系统。

## 3. 服务鉴权

每个请求携带：

```http
X-Internal-Service: product-archive-backend
X-Internal-Auth-Secret: <产品档案服务的 Auth 内部凭据>
X-Request-Id: <链路追踪 ID>
```

`X-Internal-Service` 和 `X-Internal-Auth-Secret` 必填。`X-Request-Id` 建议由调用方生成并在同一次 HTTP 重试中沿用；缺失时商城会自动生成，请求 ID 最长取 64 个字符。

商城会把这三个请求头转发给 Auth 校验：

```text
POST http://auth-backend:8000/api/internal/auth/service/validate
```

只有 Auth 校验成功，且校验结果中的 `serviceName` 为 `product-archive-backend` 时才放行。用户 Cookie、用户 Bearer Token 或前端传入的管理员字段都不能代替服务凭据。

## 4. 返回格式

JSON 接口成功：

```json
{
  "ok": true,
  "data": {},
  "requestId": "pa-call-20260827-0001"
}
```

JSON 接口失败：

```json
{
  "ok": false,
  "code": "CONVERSION_REQUEST_NOT_FOUND",
  "error": "Product conversion request not found",
  "requestId": "pa-call-20260827-0001"
}
```

最外层 `requestId` 是本次 HTTP 调用的链路追踪 ID。申请对象中的 `data.requestId` 是转正申请 UUID，两者含义不同。

媒体下载成功时直接返回文件字节，不使用 JSON 包装。媒体下载失败时仍返回上述 JSON 错误结构。当前二进制成功响应不承诺返回 `X-Request-Id` 响应头。

## 5. 申请状态和修订

对接接口使用三种申请状态：

| 状态 | 含义 | 是否终态 |
| --- | --- | --- |
| `pending` | 已提交，等待产品档案审核 | 否 |
| `approved` | 产品档案审核通过 | 是 |
| `rejected` | 产品档案驳回 | 是 |

同一个临时产品第一次提交时 `revision=1`。驳回后修改并再次提交，会生成新的申请 UUID，并把修订号递增为 `revision=2`。每个申请 UUID 对应一份不可变快照，临时产品后续变化不会改写已提交申请。

产品档案应同时保存申请 UUID 和修订号：

- 申请 UUID 是跨系统业务幂等标识。建议产品档案对 `sourceSystem=maijie-mall + sourceRequestId` 建唯一约束。
- `revision` 用于识别旧审核页、旧队列或延迟回调。
- 创建正式产品时必须使用申请快照，不能在审核完成时重新读取临时产品当前值。

## 6. 完整申请对象

列表和详情返回相同结构的完整申请对象：

```json
{
  "requestId": "f9f715a5-ed58-4560-a2f1-e57c4f12c421",
  "tempProductId": 128,
  "revision": 1,
  "status": "pending",
  "submission": {
    "note": "请录入产品档案",
    "submittedAt": "2026-08-27T09:30:18.321000+00:00",
    "submitter": {
      "userId": "02450963154881",
      "name": "张三"
    }
  },
  "decision": null,
  "createdAt": "2026-08-27T09:30:18.325000+00:00",
  "updatedAt": "2026-08-27T09:30:18.325000+00:00",
  "snapshot": {
    "schemaVersion": 2,
    "product": {},
    "classification": {},
    "media": []
  }
}
```

字段说明：

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `requestId` | UUID string | 转正申请 UUID |
| `tempProductId` | integer | 商城临时产品 ID，仅用于关联和排查 |
| `revision` | integer | 该临时产品的申请修订号 |
| `status` | string | `pending`、`approved` 或 `rejected` |
| `submission.note` | string | 提交说明 |
| `submission.submittedAt` | ISO-8601 string | 提交时间 |
| `submission.submitter.userId` | string | 商城提交人的 Auth userId 快照 |
| `submission.submitter.name` | string | 商城提交人姓名快照 |
| `decision` | object/null | 待审核时为 `null`，终态时为审核决定 |
| `createdAt` | ISO-8601 string | 申请记录创建时间 |
| `updatedAt` | ISO-8601 string | 申请记录更新时间 |
| `snapshot` | object | 本次提交的不可变产品快照 |

审核完成后的 `decision`：

```json
{
  "decision": "approved",
  "note": "资料完整，审核通过",
  "reviewer": {
    "userId": "archive-user-001",
    "name": "李四",
    "actorUserId": "",
    "actorName": ""
  },
  "archiveProduct": {
    "id": 9321,
    "sku": "MJ-JT-0001",
    "name": "智慧讲台"
  },
  "decidedAt": "2026-08-27T10:02:44.127000+00:00"
}
```

幂等重放成功时，申请对象顶层会额外包含：

```json
{
  "idempotent": true
}
```

### 6.1 `snapshot.product`

价格使用十进制字符串，以避免跨语言浮点精度损失。

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `name` | string | 产品简称 |
| `fullName` | string | 产品正式名称 |
| `kingdeeCode` | string | 金蝶编码 |
| `lifecycle` | string | 生命周期 |
| `packagingMethod` | string | 包装方式 |
| `configurationInfo` | string | 配置信息 |
| `packageSize` | object | 包装尺寸，结构为 `{length, width, height, volumeM3}`；三边单位为 cm，体积单位为 m³ |
| `grossWeight` | string | 产品毛重，单位 kg；空字符串表示未填写 |
| `optionalProductIds` | integer[] | 选配件的产品档案产品 ID，已去重，最多 200 个 |
| `sku` | string | 商城录入的 SKU/产品编码 |
| `model` | string | 产品型号 |
| `brand` | string | 品牌 |
| `legacyCategoryText` | string | 旧分类文本，仅用于兼容和辅助审核 |
| `unit` | string | 单位 |
| `supplier` | string | 供应商 |
| `purchaseCycle` | string | 采购周期 |
| `guidePrice` | string/null | 指导价 |
| `costPrice` | string/null | 成本价 |
| `tags` | string | 标签原始文本 |
| `usageGuide` | string | 使用说明 |
| `description` | string | 产品描述 |
| `specs` | string | 兼容旧数据的参数文本 |
| `archiveParameters` | array | 商城一次提交的完整结构化产品参数，产品档案审核通过时须与产品原子落库 |
| `internalRemark` | string | 内部备注 |
| `customizationConfig` | object/array/null | 定制配置 |
| `attrs` | array | 临时产品属性 |
| `remark` | string | 备注 |

`packageSize.length`、`width`、`height` 是非负、最多 6 位小数的十进制字符串；允许分别为空。仅当三边齐全时，商城按 `长 × 宽 × 高 / 1000000` 计算 `volumeM3`，并向上取至 `0.01 m³`。调用方不能信任或回写用户提交的体积值。

`optionalProductIds` 使用产品档案的产品主键，不是商城 `Product.id`。商城保存草稿和提交转正时都会确认这些 ID 已经同步到商城且对应产品未删除；产品档案审核落库时可直接把它们解析为选配件关系。

`archiveParameters`、`attrs` 和 `customizationConfig` 按商城提交内容原样冻结。金蝶代码和产品参数都是产品档案已有能力；商城不会要求用户再次录入，也不会发起第二次参数流程。产品档案审核通过时，应在同一个原子事务中使用这份快照写入产品主体和全部参数（内部如需先分配产品主键来建立参数关系，也必须属于同一事务，不能先提交半成品产品），然后一次性提交审核结果回调。产品档案应保留未知字段，以便兼容后续快照版本。

### 6.2 商城提交转正前的校验

临时产品草稿中的包装尺寸、产品毛重、选配件、金蝶代码和产品参数均可为空；一旦填写，商城会立即规范化并校验格式。提交转正时只按产品档案新增产品页的当前基础规则强制以下内容：

- 产品简称 `name`
- 产品名称 `fullName`
- 规格型号 `model`
- 品牌 `brand`
- 单位 `unit`
- 生命周期 `lifecycle`
- 完整的一级、二级、三级分类路径

目标商城类目、指导价、成本价、商品图片、金蝶代码和产品参数不作为提交转正的必填条件。未填写不代表删除这些能力；已填写的 `kingdeeCode` 和 `archiveParameters` 会完整进入冻结快照，并由产品档案在审核通过事务中处理。

### 6.3 `snapshot.classification`

示例：

```json
{
  "targetCategory": {
    "mallCategoryId": 37,
    "names": ["自制设备", "智能讲台系列产品", "讲台系列产品"],
    "path": [
      {
        "mallCategoryId": 1,
        "name": "自制设备",
        "sourceOrigin": "product_archive"
      },
      {
        "mallCategoryId": 8,
        "name": "智能讲台系列产品",
        "sourceOrigin": "product_archive"
      },
      {
        "mallCategoryId": 37,
        "name": "讲台系列产品",
        "sourceOrigin": "product_archive"
      }
    ]
  },
  "targetMallCatalog": {
    "mallCatalogId": 12,
    "path": [
      {
        "mallCatalogId": 12,
        "code": "own-device",
        "name": "自制设备"
      }
    ]
  }
}
```

所有 `mallCategoryId` 和 `mallCatalogId` 都是商城快照 ID，不是产品档案主键。产品档案应按自己掌握的分类身份或完整路径映射，不能直接把商城 ID 写入产品档案外键。

商城批准回调不会激活 `temp_pending` 分类，也不会创建分类。无法映射分类时，应由产品档案驳回或在产品档案自己的流程中处理。

### 6.4 `snapshot.media`

```json
[
  {
    "index": 0,
    "sourceUrl": "/maijie-mall-media/temp-products/2026/08/example.jpg",
    "downloadPath": "/api/internal/maijie-mall/v1/product-conversion-requests/f9f715a5-ed58-4560-a2f1-e57c4f12c421/media/0"
  }
]
```

`index` 从 `0` 开始。`sourceUrl` 只用于记录来源；产品档案必须使用 `downloadPath` 并携带内部服务凭据下载。媒体接口只允许读取 `MEDIA_URL`（当前为 `/maijie-mall-media/`）下由商城管理的本地文件。

## 7. 查询申请列表

```http
GET /api/internal/maijie-mall/v1/product-conversion-requests
```

查询参数：

| 参数 | 必填 | 说明 |
| --- | --- | --- |
| `status` | 否 | `pending`、`approved`、`rejected` 或 `all`，默认 `pending` |
| `cursor` | 否 | 非负整数或数字字符串，默认 `0` |
| `limit` | 否 | 每页数量，默认 `50`；服务端会限制到 `1` 至 `200` |
| `updatedAfter` | 否 | 只返回更新时间晚于该 ISO-8601 时间的记录 |
| `updated_after` | 否 | `updatedAfter` 的兼容别名 |

列表按商城内部记录 ID 升序读取，并筛选 `id > cursor`。`cursor` 和 `limit` 不能转为整数时返回 `INVALID_PAGINATION`。负数 `cursor` 按 `0` 处理；小于 `1` 的 `limit` 按 `1` 处理，大于 `200` 的按 `200` 处理。

待审核列表还会排除已被过渡期商城旧审核流程处理的临时产品，防止产品档案重复审核。

响应：

```json
{
  "ok": true,
  "data": {
    "items": [
      {
        "requestId": "f9f715a5-ed58-4560-a2f1-e57c4f12c421",
        "tempProductId": 128,
        "revision": 1,
        "status": "pending",
        "submission": {
          "note": "请录入产品档案",
          "submittedAt": "2026-08-27T09:30:18.321000+00:00",
          "submitter": {
            "userId": "02450963154881",
            "name": "张三"
          }
        },
        "decision": null,
        "createdAt": "2026-08-27T09:30:18.325000+00:00",
        "updatedAt": "2026-08-27T09:30:18.325000+00:00",
        "snapshot": {
          "schemaVersion": 2,
          "product": {},
          "classification": {},
          "media": []
        }
      }
    ],
    "nextCursor": "1287"
  },
  "requestId": "pa-list-0001"
}
```

`nextCursor` 是当前实现返回的数字字符串。只有服务端检测到下一页时才返回数字字符串，否则为 `null`；响应中没有 `hasMore` 字段。调用方应在 `nextCursor != null` 时把它原样传给下一次请求，并按申请 `requestId` 去重。

请求示例：

```bash
curl -sS \
  -H 'Accept: application/json' \
  -H 'X-Internal-Service: product-archive-backend' \
  -H 'X-Internal-Auth-Secret: <product-archive-secret>' \
  -H 'X-Request-Id: pa-list-0001' \
  'http://maijie-mall-backend:8000/api/internal/maijie-mall/v1/product-conversion-requests?status=pending&limit=50&cursor=0'
```

## 8. 查询申请详情

```http
GET /api/internal/maijie-mall/v1/product-conversion-requests/{request UUID}
```

成功响应中的 `data` 是第 6 节定义的完整申请对象。

```bash
curl -sS \
  -H 'Accept: application/json' \
  -H 'X-Internal-Service: product-archive-backend' \
  -H 'X-Internal-Auth-Secret: <product-archive-secret>' \
  -H 'X-Request-Id: pa-detail-0001' \
  'http://maijie-mall-backend:8000/api/internal/maijie-mall/v1/product-conversion-requests/f9f715a5-ed58-4560-a2f1-e57c4f12c421'
```

## 9. 下载申请媒体

```http
GET /api/internal/maijie-mall/v1/product-conversion-requests/{request UUID}/media/{index}
```

```bash
curl -sS \
  -H 'X-Internal-Service: product-archive-backend' \
  -H 'X-Internal-Auth-Secret: <product-archive-secret>' \
  -H 'X-Request-Id: pa-media-0001' \
  -o product-image.jpg \
  'http://maijie-mall-backend:8000/api/internal/maijie-mall/v1/product-conversion-requests/f9f715a5-ed58-4560-a2f1-e57c4f12c421/media/0'
```

成功响应是原始文件字节，并根据文件名推断 `Content-Type`。产品档案下载后应把文件复制到自己的受管存储，不能把商城媒体 URL 当作正式产品的长期图片地址。

以下情况会失败：

- 申请不存在：`404 CONVERSION_REQUEST_NOT_FOUND`。
- 快照中没有该序号：`404 CONVERSION_MEDIA_NOT_FOUND`。
- `sourceUrl` 不属于商城本地 `MEDIA_URL`：`409 CONVERSION_MEDIA_NOT_LOCAL`。
- 快照路径对应的本地文件不存在：`404 CONVERSION_MEDIA_NOT_FOUND`。

## 10. 回传审核决定

```http
PUT /api/internal/maijie-mall/v1/product-conversion-requests/{request UUID}/decision
```

除服务鉴权头外，必须携带：

```http
Content-Type: application/json
Idempotency-Key: <本次审核决定的稳定唯一键>
```

`Idempotency-Key` 最长 128 个字符。网络超时或收到可重试错误时，必须使用相同 Key 和完全相同的 JSON 业务内容重试。

请求字段：

| 字段 | 必填 | 说明 |
| --- | --- | --- |
| `revision` | 是 | 可转为整数，且必须等于该申请修订号 |
| `decision` | 是 | `approved` 或 `rejected`，服务端转为小写后判断 |
| `reviewer` | 是 | 审核人对象 |
| `reviewer.userId` | 是 | 产品档案审核人的 Auth userId，最多 128 字符 |
| `reviewer.name` | 是 | 审核人姓名，最多 80 字符 |
| `reviewer.actorUserId` | 否 | 代理操作时实际操作人 ID，最多保留 128 字符 |
| `reviewer.actorName` | 否 | 代理操作时实际操作人姓名，最多保留 80 字符 |
| `note` | 驳回时是 | 审核说明；`rejected` 时必须为非空文本 |
| `archiveProduct` | 通过时是 | 产品档案正式产品对象，商城原样保留未知字段 |
| `archiveProduct.id` | 通过时是 | 可转为正整数的产品档案产品 ID |

### 10.1 审核通过

产品档案必须先提交原子创建正式产品及其全部参数的事务，再回调商城：

```json
{
  "revision": 1,
  "decision": "approved",
  "reviewer": {
    "userId": "archive-user-001",
    "name": "李四",
    "actorUserId": "",
    "actorName": ""
  },
  "note": "资料完整，审核通过",
  "archiveProduct": {
    "id": 9321,
    "sku": "MJ-JT-0001",
    "name": "智慧讲台"
  }
}
```

```bash
curl -sS -X PUT \
  -H 'Content-Type: application/json' \
  -H 'Accept: application/json' \
  -H 'X-Internal-Service: product-archive-backend' \
  -H 'X-Internal-Auth-Secret: <product-archive-secret>' \
  -H 'X-Request-Id: pa-decision-0001' \
  -H 'Idempotency-Key: archive-review-f9f715a5-ed58-4560-a2f1-e57c4f12c421-r1' \
  --data '{"revision":1,"decision":"approved","reviewer":{"userId":"archive-user-001","name":"李四"},"note":"资料完整，审核通过","archiveProduct":{"id":9321,"sku":"MJ-JT-0001","name":"智慧讲台"}}' \
  'http://maijie-mall-backend:8000/api/internal/maijie-mall/v1/product-conversion-requests/f9f715a5-ed58-4560-a2f1-e57c4f12c421/decision'
```

首次成功响应中的 `data` 是第 6 节的完整申请对象，`status` 为 `approved`，`decision.archiveProduct` 为回调中保存的对象。商城会把 `archiveProduct.id` 记录为临时产品的产品档案 ID，但不会创建商城 `Product` 或激活分类。

### 10.2 驳回

```json
{
  "revision": 1,
  "decision": "rejected",
  "reviewer": {
    "userId": "archive-user-001",
    "name": "李四"
  },
  "note": "产品正式名称和分类不匹配，请修改后重新提交"
}
```

成功后申请状态为 `rejected`，`decision.archiveProduct` 为 `null`。用户修改临时产品并重新提交时会产生新的申请 UUID 和更高的修订号。

## 11. 幂等和冲突规则

判断顺序和当前实现一致：

1. `revision` 与 URL 对应申请不一致，立即返回 `409 STALE_CONVERSION_REVISION`。
2. 当前申请保存的 Key 与本次 `Idempotency-Key` 相同，且规范化请求体完全相同，返回幂等成功；响应申请对象包含 `idempotent: true`。
3. 当前申请保存的 Key 与本次 Key 相同，但规范化请求体不同，返回 `409 IDEMPOTENCY_KEY_REUSED`。
4. 申请已为终态，使用不同 Key 回传相同终态语义时，也返回幂等成功并包含 `idempotent: true`：
   - 已 `approved`，本次仍为 `approved` 且 `archiveProduct.id` 相同。
   - 已 `rejected`，本次仍为 `rejected`。
5. 申请已为终态，使用不同 Key 回传反向决定，或通过决定中的产品档案产品 ID 不同，返回 `409 CONVERSION_ALREADY_DECIDED`。
6. 当前申请不是该临时产品的最新修订，返回 `409 STALE_CONVERSION_REVISION`。
7. 商城临时产品已经不处于可审核的 `pending` 状态，返回 `409 CONVERSION_STATE_MISMATCH`。
8. 只有通过以上校验的第一个并发请求会原子地写入决定、关闭商城过渡任务并记录审计。

相同终态语义使用不同 Key 时，审核人、备注或 `archiveProduct` 的其他附加字段不同，不会覆盖第一次保存的审核记录；响应仍返回第一次保存的申请数据。

## 12. 错误码

以下是当前实现可能返回的主要错误：

| HTTP | `code` | 说明 |
| --- | --- | --- |
| 400 | `INVALID_JSON` | 请求体不是合法 JSON 对象 |
| 403 | `MISSING_INTERNAL_CREDENTIALS` | 缺少内部服务名或密钥 |
| 403 | `INVALID_INTERNAL_SECRET` | Auth 拒绝内部密钥 |
| 403 | `UNKNOWN_INTERNAL_SERVICE` | Auth 不认识调用服务 |
| 403 | `INTERNAL_SERVICE_REJECTED` | Auth 返回了无效的服务校验结果 |
| 403 | `INTERNAL_SERVICE_MISMATCH` | Auth 校验出的服务身份与请求头不一致 |
| 403 | `INTERNAL_SERVICE_FORBIDDEN` | 调用方不是产品档案服务 |
| 404 | `CONVERSION_REQUEST_NOT_FOUND` | 申请 UUID 不存在 |
| 404 | `CONVERSION_MEDIA_NOT_FOUND` | 媒体序号或本地文件不存在 |
| 409 | `CONVERSION_MEDIA_NOT_LOCAL` | 媒体来源不属于商城本地媒体目录 |
| 409 | `IDEMPOTENCY_KEY_REUSED` | 同一 Key 被用于不同规范化请求体 |
| 409 | `STALE_CONVERSION_REVISION` | 请求修订号不匹配，或已有更新修订 |
| 409 | `CONVERSION_ALREADY_DECIDED` | 终态申请收到冲突的审核决定 |
| 409 | `CONVERSION_STATE_MISMATCH` | 临时产品状态已经不接受该决定 |
| 422 | `INVALID_PAGINATION` | `cursor` 或 `limit` 不能转为整数 |
| 422 | `INVALID_CONVERSION_STATUS` | `status` 不是允许值 |
| 422 | `INVALID_UPDATED_AFTER` | 更新时间过滤值不是 ISO-8601 时间 |
| 422 | `IDEMPOTENCY_KEY_REQUIRED` | 缺少 `Idempotency-Key` |
| 422 | `INVALID_IDEMPOTENCY_KEY` | `Idempotency-Key` 超过 128 字符 |
| 422 | `REVISION_REQUIRED` | `revision` 缺失或不能转为整数 |
| 422 | `INVALID_DECISION` | `decision` 不是 `approved` 或 `rejected` |
| 422 | `REVIEWER_REQUIRED` | 审核人对象或必填审核人字段缺失 |
| 422 | `ARCHIVE_PRODUCT_ID_REQUIRED` | 通过时缺少有效的正整数产品档案 ID |
| 422 | `REVIEW_NOTE_REQUIRED` | 驳回时没有非空原因 |
| 422 | `VALIDATION_ERROR` | 其他字段校验错误 |
| 405 | `METHOD_NOT_ALLOWED` | 路径不支持该 HTTP 方法 |
| 500 | `INTERNAL_SERVER_ERROR` | 商城内部未处理异常 |
| 503 | `AUTH_SERVICE_NOT_CONFIGURED` | 商城没有配置 Auth 服务校验地址 |
| 503 | `AUTH_SERVICE_UNAVAILABLE` | 商城无法完成 Auth 服务凭据校验 |

网络异常、`500` 和 `503` 可以使用相同幂等键及相同业务内容退避重试。`400`、`403`、`404`、`409`、`422` 需要先按错误码处理，不能盲目重试。

## 13. 审核回调和目录同步竞态

审核回调与既有产品目录同步相互独立，先后顺序不保证：

- 回调先到：商城先把申请标记为 `approved` 并记录产品档案 ID，正式产品要等后续目录同步后才出现在商城。
- 目录同步先到：同步任务可先按产品档案 ID 写入商城镜像；回调到达时只关联已有镜像，不创建第二条产品。
- 同步延迟或失败：不能回退审核结果，也不能让商城本地补建正式产品，应修复或重试产品档案目录同步。

产品档案必须：

1. 在同一个事务中创建正式产品及快照中的全部 `archiveParameters`；任一写入失败都必须整体回滚，事务成功后才能发送 `approved`。
2. 按商城申请 UUID 对产品创建做幂等，避免网络重试创建重复产品。
3. 回调失败时不撤销已经提交的产品档案产品。
4. 使用相同 `Idempotency-Key` 和相同业务内容重试回调。

商城保证 `approved` 回调不执行本地产品创建，也不激活 `temp_pending` 或其他分类。商城只记录产品档案 ID；商品展示继续依赖目录同步。

## 14. 过渡期和切换要求

商城现有浏览器审核接口仅在对接过渡期保留：

```text
POST /api/maijie-mall/temp-products/{id}/conversion-review/approve
POST /api/maijie-mall/temp-products/{id}/conversion-review/reject
POST /api/maijie-mall/temp-products/{id}/convert-to-product
```

这些旧接口仍代表“商城自己审核并创建本地产品”的旧职责，不能与产品档案审核长期并行。正式切换前必须：

1. 产品档案部署申请读取、媒体复制、审核建档和幂等回调能力。
2. 双方验证通过、驳回、回调重试、过期修订和目录同步。
3. 处理既有 `pending` 申请，避免遗漏或重复审核。
4. 在服务端停用商城旧批准接口和审核入口，确保只有产品档案能作出新决定。
5. 再移除商城的转正产品管理、新分类维护和相关审核权限界面。

旧商城批准和产品档案批准同时开放可能生成重复正式产品。正式切换不能只依赖人工约定，必须停用旧批准能力。

## 15. 产品档案建议接入流程

```text
定时或事件触发
  -> GET pending 申请，按 nextCursor 分页
  -> 按申请 requestId upsert 产品档案审核单
  -> GET 申请详情
  -> GET 每个 media/{index}，复制到产品档案存储
  -> 产品档案用户审核
     -> rejected：PUT decision
     -> approved：事务内按申请 requestId 原子创建正式产品及全部参数并提交
                  -> PUT decision，携带 archiveProduct.id
  -> 回调超时或服务错误：使用原 Idempotency-Key 和原业务内容重试
```

建议产品档案保存：

```text
mallConversionRequestId
mallConversionRevision
mallSnapshotSchemaVersion
mallSubmittedAt
mallSubmittedUserId
mallDecisionIdempotencyKey
mallDecisionSyncedAt
```

历史申请可能仍是 `schemaVersion=1`，其中没有 `packageSize`、`grossWeight` 和 `optionalProductIds`；产品档案应按空值兼容。新申请使用 `schemaVersion=2`。收到其他未知版本时，不应静默忽略整个快照；产品档案应保留原 JSON 并暂停自动建档，完成版本兼容后再处理。
