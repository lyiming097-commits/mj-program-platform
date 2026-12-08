# 产品档案读取产品版本接口

本接口由开发管理提供，仅供产品档案后端读取产品档案来源的产品版本及附件。产品档案负责检查当前用户的产品访问权限和字段权限，再由其后端代理请求。产品档案桌面通过四个只读字段接入，具体入口及权限迁移见其 README。

## 调用与认证

内网基础地址：`http://dev-management-backend:8000`，两端使用平台 `mj_services` 网络。本接口未注册公网网关路由，浏览器不得直接调用或持有内部服务密钥。

每次列表、预览、下载请求都必须携带：

```http
X-Internal-Service: product-archive-backend
X-Internal-Auth-Secret: <产品档案服务自己的内部密钥>
X-Request-Id: <可选链路 ID，最多 64 字符>
```

产品档案从现有 Docker Secret `AUTH_SERVICE_INTROSPECTION_SECRET_FILE` 读取自己的凭据。开发管理将凭据转交 Auth 的 `/api/internal/auth/service/validate` 校验，并仅放行验证通过的 `product-archive-backend`。不要求用户 Bearer Token 或开发管理 `version.view` 权限；普通用户凭据不能替代内部服务凭据。

响应头携带 `X-Request-Id`；未提供时自动生成，超长时截取前 64 字符。所有响应使用 `Cache-Control: private, no-store`。读取不会刷新产品目录、补建主干、创建版本或写入审计。

## 产品分支与版本列表

```http
GET /internal/dev-management/v1/products/{productArchiveId}/versions?page=1&pageSize=20&includeInactive=true
```

`productArchiveId` 为产品档案产品的正整数 ID。仅返回开发管理中该 ID 的产品档案来源记录，不匹配产品名称，也不包含自定义产品树数据。目录中已删除或停用产品的历史版本仍可读取；产品不存在或没有版本数据时，首个分页请求返回成功空结果，不回调产品档案验证 ID。

| 参数 | 默认值 | 规则 |
| --- | --- | --- |
| `page` | `1` | 正整数，不得超出可用页数 |
| `pageSize` | `20` | `1` 至 `100` 的整数 |
| `includeInactive` | `true` | 仅接受小写 `true` 或 `false`；`false` 排除停用分支及其版本 |

重复传入上述同一参数、空值或非法值返回 `400 INVALID_REQUEST`。页面超出范围返回 `400 INVALID_PAGE`。空结果的 `totalPages` 为 `1`，`page=1` 返回空数组。

成功响应结构：

```json
{
  "ok": true,
  "requestId": "product-version-read",
  "data": {
    "productArchiveId": 101,
    "branches": [],
    "items": [],
    "page": 1,
    "pageSize": 20,
    "total": 0,
    "totalPages": 1
  }
}
```

`branches` 在每页均返回该产品符合停用筛选的完整分支列表，包括零版本主干；`items` 仅返回当前页未删除的版本。调用方依次读取至 `totalPages`，通过 `branchId` 和 `parentBranchId` 重建层级。分页为当前数据的实时读取，不提供跨页快照；数据变化后可重新读取列表。

分支沿用开发管理现有排序：分支类型、默认主干顺序、名称、ID。默认主干依次为结构图纸、电路图纸、固件程序、原理图，人工改名后仍保留其默认主干位置。版本按 `releaseDate` 倒序排列，空日期置后，同日期按 ID 倒序。

### 分支字段

| 字段 | 内容 |
| --- | --- |
| `id` / `branchNo` / `name` | 分支 ID、编号和名称 |
| `branchType` | `main`、`iterating` 或 `frozen` |
| `parentBranchId` / `baseVersionId` | 父分支和基础版本 ID，主干可为 `null` |
| `status` | `active` 或 `inactive` |
| `mainKind` | 默认主干的稳定业务类型：`structure`、`circuit`、`firmware`、`schematic`；其他主干及子分支为 `null`，改名不改变该类型 |
| `versionCount` | 该分支未删除版本的总数，不受版本分页限制 |

### 版本字段

| 字段 | 内容 |
| --- | --- |
| `id` / `logNo` / `branchId` | 版本 ID、记录编号、所属分支 ID |
| `versionType` / `version` | 版本类型和版本号 |
| `author` / `releaseDate` | 作者姓名快照和日期；日期为 `YYYY-MM-DD` 或 `null` |
| `initialRequirement` / `updates` | 版本主题及更新内容，保留原始文本 |
| `verifications` | 按 `procurement`、`production`、`test` 顺序返回三个核验项 |
| `verificationRevision` | 当前核验修订号，只读 |
| `attachments` | 按附件排序值及关联 ID 排列的当前可读取附件 |
| `createdAt` / `updatedAt` | ISO 8601 时间 |

每个核验项包含 `kind`、`verified`、`userId`、`userName` 和 `verifiedAt`；未核验时姓名/ID 为空、时间为 `null`。返回范围不包含客户 ID、客户名称、关联需求、存储地址或存储层内部字段。默认主干仅公开上述稳定业务类型 `mainKind`。

### 版本号规范

`version` 统一为大写 `V` 前缀，字段结构和内部记录编号 `logNo` 不变。业务接口 `POST /api/dev-management/versions` 与 `PATCH /api/dev-management/versions/{id}` 在写入前规范版本号：`1.0`、`V1.0`、`v1.0` 均保存为 `V1.0`，已有大写 `V` 不重复添加，其他主体字符保持不变。含前缀最多 128 字符，超长返回 `400 / VERSION_LABEL_TOO_LONG`；规范化后同一版本线内重名沿用 `409 / VERSION_LABEL_EXISTS`，不同版本线可使用相同编号。

迁移 `0079_normalize_version_label_prefix` 同时补齐停用版本线和软删除记录，保留来源版本引用、所有业务关联、核验、时间及历史审计；同版本线冲突（包括软删除记录）或超长会在任何更新前阻止整个迁移并报告 ID。普通版本读取、分支 `baseVersion.version` 和本内部接口在迁移后直接读取统一的数据库值，不在 GET 时修复或写入。反向迁移不自动去掉前缀，恢复原始值须使用迁移前备份。

## 按默认主干读取（产品档案只读字段）

产品档案的“结构图纸”“电路图纸”“固件程序”“原理图”分别对应 `structure`、`circuit`、`firmware`、`schematic`。固定字段使用以下专用路径，避免按分支名称或排序位置匹配：

```http
GET /internal/dev-management/v1/products/{productArchiveId}/main-branches/{mainKind}/versions?page=1&pageSize=100&includeInactive=true
GET /internal/dev-management/v1/products/{productArchiveId}/main-branches/{mainKind}/versions/{versionId}/attachments/{attachmentId}/preview
GET /internal/dev-management/v1/products/{productArchiveId}/main-branches/{mainKind}/versions/{versionId}/attachments/{attachmentId}/download
```

列表先限定对应默认主干及其所有下级分支，再应用停用筛选和版本分页；响应 `data` 额外返回 `mainKind`，其他字段、认证及错误约定与完整列表一致。默认主干尚未初始化时返回空结果，不创建数据；非法 `mainKind` 返回 `400 INVALID_REQUEST`。人工新建的同名主干不会混入。

这组附件路径除产品→版本→附件外，还验证版本属于指定主干或其后代；改成其他字段的主干类型会返回 `404 ATTACHMENT_NOT_FOUND`。产品档案后端先验证对应字段权限，再调用专用路径。列表中的附件 URL 仍遵循下面的通用内网格式，产品档案须重新生成自己的、包含主干类型的受权限保护路径，不能将通用地址直接透传给浏览器。

## 附件预览与下载

附件元数据包含 `id`、`name`、`contentType`、`size`（字节）、`category`、`uploadedAt`、`previewUrl` 和 `downloadUrl`。URL 为相对于开发管理内网基础地址的路径：

```http
GET /internal/dev-management/v1/products/{productArchiveId}/versions/{versionId}/attachments/{attachmentId}/preview
GET /internal/dev-management/v1/products/{productArchiveId}/versions/{versionId}/attachments/{attachmentId}/download
```

每次读取均校验服务凭据及完整产品→版本→附件关联。停用分支的附件可读取；已删除主干/分支、已删除版本、已删除附件、已到保留期回收状态或永久清理的关联、错误归属及文件不存在均返回 `404 ATTACHMENT_NOT_FOUND`。列表获取后附件状态变化，也会在文件读取时重新检查。

主干删除后，完整列表和按类型读取均排除其全部层级、版本及附件，`includeInactive=true` 不包含软删除记录。默认主干在下一次成功目录刷新时可能以新 ID 补建为空主干，旧内容不会恢复；内部 GET 不触发补建。调用方应以当前响应更新缓存，不沿用删除前的分支或版本 ID。

成功时返回原始文件字节流及真实 MIME 类型，预览为 `Content-Disposition: inline`，下载为 `attachment`，文件名支持 UTF-8。复用现有传输限速设置，所有产品档案服务请求共享 `service:product-archive-backend` 下载限速主体。响应携带 `Content-Length`、`X-Accel-Buffering: no`、`X-Content-Type-Options: nosniff`、`Cross-Origin-Resource-Policy: same-origin` 和限制性 CSP。预览另设 `X-Frame-Options: SAMEORIGIN`，允许产品档案通过同源代理嵌入。HTML 预览为无脚本沙箱，不生成公开附件或脚本链接。

当前文件接口提供 GET 全文件读取，未提供 Range 分段或 HEAD 契约。浏览器支持的格式可预览，其余格式由产品档案提供下载入口。产品档案接入时应向用户公开自己的鉴权代理路径，每次代理请求检查用户权限，并保留文件安全头、缓存策略和内容处置头；内部 URL 及服务凭据只由后端使用。

## 错误

JSON 错误结构：

```json
{
  "ok": false,
  "code": "ATTACHMENT_NOT_FOUND",
  "error": "版本附件不存在或已不可读取",
  "requestId": "product-version-read"
}
```

| HTTP | 常见代码 | 含义 |
| --- | --- | --- |
| `400` | `INVALID_REQUEST` / `INVALID_PAGE` | ID 或查询参数非法、页数超限 |
| `403` | `MISSING_INTERNAL_CREDENTIALS` | 缺少服务名或密钥 |
| `403` | `INVALID_INTERNAL_SECRET` / `UNKNOWN_INTERNAL_SERVICE` | Auth 拒绝凭据，保留其错误代码 |
| `403` | `INTERNAL_SERVICE_MISMATCH` / `INTERNAL_SERVICE_FORBIDDEN` | 验证身份不匹配或调用服务不在白名单 |
| `404` | `ATTACHMENT_NOT_FOUND` | 文件或有效关联不存在 |
| `405` | `METHOD_NOT_ALLOWED` | 仅支持 GET，不接受写入 |
| `503` | `AUTH_SERVICE_UNAVAILABLE` | Auth 不可用或响应无法解析 |
| `500` | `INTERNAL_SERVER_ERROR` | 未预期错误，不返回存储或凭据细节 |

Auth 返回其他认证错误时沿用现有平台错误映射。调用方可对暂时性的 `503` 有限重试；权限错误、参数错误及 `404` 不应无限重试。
