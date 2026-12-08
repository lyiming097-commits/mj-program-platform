# 平台基础数据查询接口

后台管理与各业务应用使用相同的权威数据源。这里的“对外接口”供平台其他应用的后端调用，通过内部服务凭据认证；不向公网或浏览器开放 `/api/internal/*`。

## 数据归属

| 基础数据 | 唯一维护来源 | 稳定标识 | 调用服务 |
| --- | --- | --- | --- |
| 我司主体 | Auth 平台主体主数据，后台管理独立维护 | `id` | `http://auth-backend:8000` |
| 省、市、区县 | Auth 数据库发布的行政区目录，后台管理列表与搜索都读取该目录 | 六位字符串 `code` | `http://auth-backend:8000` |
| 工商企业资料与查询历史 | Auth 工商模块统一查询外部工商服务，并在 Auth 数据库保存资料与查询快照 | 企业内部 `id`、统一社会信用代码 | `http://auth-backend:8000` |
| 员工、部门 | Auth 钉钉组织目录 | `userId`、`deptId` | 见 [Auth 内部接口说明](../ai写代码前必读/auth内部接口说明.md) |

我司主体、省市区及工商资料均由后台管理/Auth 自己的 `auth_db` 存储。主体接口实时读取后台管理/Auth；新增、改名或删除后，下一次查询直接反映当前记录。行政区初始发布版本为 `vant-area-data-2.2.0`，包含 34 个省级、369 个市级、3478 个区县，完整目录、查询与精确取数都返回所读数据库版本的 `revision`。该目录不是业务销售区域配置，也不保证覆盖数据版本之后的行政区划调整。

## 调用方式

服务间查询接口使用 `POST` 和 JSON 请求体，仅查询数据，不修改基础数据。后台管理接口的增删改仅向后台管理员开放。调用方通过自己的 `app.manifest.yaml` 登记内部服务名及独立 Secret，按 [内部认证契约](../ai写代码前必读/auth内部接口说明.md#2-内部调用认证) 发送：

```http
Content-Type: application/json
X-Internal-Service: <调用方登记的 SERVICE_NAME>
X-Internal-Auth-Secret: <调用方自己的 Docker Secret>
X-Request-Id: <可选链路追踪编号>
```

Auth 直接验证登记的服务凭据，后台管理维护独立校验平台管理权限；CRM 是使用方，通过自己的服务凭据读取平台主体。校验失败或平台接口不可用时拒绝取数，不读取 CRM 旧表回退。业务应用先校验当前用户的业务权限，再由后端调用目录，不能把内部 Secret 发送给前端。

## 我司主体

| 接口 | 请求体 | 用途 |
| --- | --- | --- |
| `/api/internal/directory/company-entities/search` | `{"keyword":"迈杰","limit":20,"offset":0}` | 搜索或分页列举主体 |
| `/api/internal/directory/company-entities/search` | `{"all":true}` | 一次返回全部当前主体，不分页 |
| `/api/internal/directory/company-entities/get` | `{"id":17}` | 按明确的主体 ID 精确读取 |

`id:17` 仅为请求示例；调用时使用搜索结果中的实际 ID。`get` 同时接受十进制 ID 字符串，未知或已删除 ID 返回 `404 COMPANY_ENTITY_NOT_FOUND`，不会按名称或 ID 子串替换成其他主体。

搜索匹配公司名称、税号、ID、全拼和拼音首字母；名称和税号支持不区分大小写的子串匹配，拼音不区分大小写，忽略拼音中的空格、连字符和英文撇号。`keyword` 可省略或为空，此时返回全部主体的当前页，也可使用兼容字段 `q`。关键词最多 100 字符；`limit` 默认 20、范围 1–100；`offset` 默认 0、不得为负。分页参数必须是整数或十进制整数字符串。

`all` 默认 `false`；传 `true` 时一次返回所有匹配主体，不受默认 20 条或分页上限 100 条截断。`{"all":true}` 读取全部当前主体，`{"all":true,"keyword":"迈杰"}` 读取全部匹配结果；软删除记录不返回。全量模式不得同时传 `limit` 或 `offset`，否则返回 400。JSON 推荐使用布尔值；兼容查询字符串 `true`/`false`/`1`/`0`，其他值返回 400。

搜索响应包含 `ok`、`directoryRevision`、`keyword`、`all`、`total`、`count`、`items`；分页模式另含 `limit`、`offset`，全量模式中 `count = total = items.length`。精确查询响应包含 `ok`、`item`。每条目录记录只含 `id`、`companyName`、`pinyin`、`pinyinInitials`；可用税号搜索，但不在最小目录响应中披露税号或其他管理资料。税号、开户行、账号、地址和电话通过后台管理 `/api/directory/company-entities` 管理接口维护。管理列表与服务间搜索返回 `directoryRevision`，继续传相同值时版本变化返回 `409 DIRECTORY_REVISION_CONFLICT`，全量模式同样校验版本。PUT 请求体和 DELETE 查询参数须传当前记录的 `revision`，过期返回 `409 REVISION_CONFLICT`，保留草稿并重新核对。

合同/财务使用方通过 `POST /api/internal/directory/company-entities/profiles/search` 与 `profiles/get` 读取主体业务资料，参数与上述搜索/精确查询一致；受控搜索还支持 `name` 按完整名称或旧合同简称精确匹配，用于历史兼容，新业务保存稳定主体 ID。受控资料包含目录字段以及 `category`（旧合同简称兼容）、税号、银行、账号、地址、电话、记录 `revision` 和 `updatedAt`。目前仅允许 Auth 已登记的 `crm`、`production-order-new` 应用调用；其他服务返回 `403 COMPANY_PROFILE_FORBIDDEN`，添加其他使用方需明确其用途与披露范围。内部接口全部只读。

后台管理使用 `GET/POST /api/directory/company-entities` 和 `GET/PUT/DELETE /api/directory/company-entities/<id>`。管理列表同样支持名称、税号、ID和拼音搜索，以及 `GET /api/directory/company-entities?all=true` 一次返回全部资料；桌面主体页使用该全量请求，并用权威拼音字段及税号进行本地搜索。删除为软删除，退出当前目录，历史 ID 和变更记录保留。

CRM 的 `/api/crm/company-entities`、生产订单兼容读取接口以及旧 CRM 内部目录地址都转发至平台。CRM 的主体写入入口返回 405。原数据通过 [主体迁移步骤](PLATFORM_COMPANY_ENTITY_MIGRATION.md) 导入 Auth，保留原 ID；CRM 原表仅用于导出和历史审计。

### 多银行账户（2026-11-18 已发布）

管理接口与受控 `profiles/*` 的主体资料增加有序 `bankAccounts` 数组，每行格式为 `{"bankAccount":"000123","bankName":"开户行全称","bankCode":"001234567890"}`。账户和开户行为必填字符串，分别最多 64、255 字符；行号可空，最多 64 字符。保留账号和行号的前导零；首尾空格会清理。一次保存 1–100 行，同一主体不允许账户重复（忽略空白与英文字母大小写）。新页面 PUT/POST 传完整数组，删除某行即从数组中移除。银行子表单与主体共用 `revision`，整笔校验、保存和审计均在同一事务内。

列表响应在管理/受控资料范围内返回 `capabilities: {"bankAccounts": true}`。普通内部目录继续只披露 `id/companyName/pinyin/pinyinInitials`，不增加银行资料；全部权限与代理审计沿用原有契约。

资料响应中的顶层 `bankName`、`bankAccount` 和新增 `bankCode` 为第一行的兼容投影；旧数据库单值列同步第一行，现有 CRM/订单调用不需要同时升级。旧客户端不传 `bankAccounts` 且银行单值未变时，保留完整子表单。已有多个账户或行号时，旧客户端尝试修改银行单值返回 `409 BANK_ACCOUNTS_REQUIRED`，须刷新为新版编辑，避免丢掉其他账户或行号。新建旧格式主体仍转换为一个银行账户。

迁移 `0032_company_entity_bank_accounts` 增加 JSON 子表单存储（数据库默认空数组，兼容旧应用回滚写入）并从历史单值回填第一行，包含软删除主体；保留原 ID、税号、时间戳和 revision，不虚构缺失的行号。原来无银行资料的记录仍可查看，编辑保存时须补充银行资料。导入命令同时写入子表单；迁移不提供有损的自动反向操作，正式发布前按服务器统一备份流程备份 Auth 数据库。生产尚未升级接口时，新前端通过能力标记禁止提交，保留试填体验。

## 省市区域

迁移 `0022_administrative_region_database` 建立 `platform_administrative_region_directories`（版本、来源指纹、总数及当前发布状态）与 `platform_administrative_regions`（代码、名称、层级、父级、拼音及顺序），并一次性导入冻结种子。运行时只读当前发布的数据库目录；文件不参与查询，也不作失败回退。每次响应从同一个版本生成树、统计、搜索及路径，版本切换不受进程缓存影响。未发布、记录数量不完整、父级缺失或数据库不可用时返回 `503 REGION_DIRECTORY_UNAVAILABLE`。

迁移用 `identity_api/data/administrative_regions.json` 已冻结并校验 SHA256，后续更新不得覆盖这个种子；新增版本应通过独立的数据迁移导入全部记录后，事务内切换唯一当前版本，已发布版本保留。后台页面保持只读，业务区域与业务权限不写入这些目录表。

| 接口 | 请求体 | 用途 |
| --- | --- | --- |
| `/api/internal/directory/administrative-regions` | `{}` 或 `{"ifRevision":"已缓存版本"}` | 读取完整三级目录；版本相同仅返回 `ok`、`revision`、`notModified: true` |
| `/api/internal/directory/administrative-regions/search` | `{"keyword":"yhq","level":"district","parentCode":"330100","limit":20,"offset":0}` | 搜索、按层级列举或查询父级下的直属区域 |
| `/api/internal/directory/administrative-regions/get` | `{"code":"330110"}` | 按明确代码精确读取区域及归属路径 |

完整目录的 `items` 为省级列表，省级记录中的 `cities` 为市级列表，市级记录中的 `districts` 为区县列表。每级都包含 `code`、`name`、`pinyin`、`pinyinInitials`；`stats` 包含 `provinces`、`cities`、`districts`。

查询参数：

- `keyword`：匹配当前级名称、六位代码、全拼或首字母，最多 100 字符；可用 `q`。这里的区域 ID 使用稳定行政区代码 `code`（例如 `330110`），调用方保存代码字符串，不使用数据库内部主键。为空时按其余条件列举目录。
- `level`：省略或空字符串表示全部级别；可指定 `province`、`city`、`district`。
- `parentCode`：省略表示不限定父级；空字符串表示省级根目录；六位字符串表示只查该父级的直属下级。例如 `340000` 返回安徽省市级目录，`340100` 返回合肥市区县。区县没有下级，结果为空。
- `province`：省份完整名称或代码，限定该省的直属市级。结合 `city`（该省内城市完整名称或代码）限定该市直属区县。例如 `{"province":"浙江省","city":"杭州市","level":"district","keyword":"yhq"}`。不能单传 `city`；同时传 `parentCode` 时必须一致，不接受跨省市组合。
- `revision`：可选，搜索时与已加载目录版本对齐，不一致返回 `409 REGION_REVISION_CONFLICT`。
- `limit`：默认 100、范围 1–100；`offset` 默认 0、不得为负。分页参数必须是整数或十进制整数字符串。

所有条件组合生效，筛选后再分页。未知 `code` / `parentCode` 返回 `404 REGION_NOT_FOUND`；数字类型或非六位字符串代码返回 `400 INVALID_REQUEST`。

搜索响应包含 `ok`、`revision`、`keyword`、`level`、`parentCode`、`limit`、`offset`、`total`、`count`、`items`。精确读取返回 `ok`、`revision` 和 `item`。平铺记录示例：

```json
{
  "code": "330110",
  "name": "余杭区",
  "pinyin": "yuhangqu",
  "pinyinInitials": "yhq",
  "level": "district",
  "levelLabel": "区县",
  "parentCode": "330100",
  "path": "浙江省 / 杭州市 / 余杭区",
  "provinceCode": "330000",
  "cityCode": "330100"
}
```

`parentCode` 表示实际直属父级。省级记录的 `cityCode` 沿用管理页用于跳转至首个城市的兼容字段，不能用它判断省级记录的父级。

## 后续基础数据接入规则

### 国家目录（2026-11-17，已正式发布）

Auth 为权威服务，稳定标识为 ISO 3166-1 alpha-2。`GET /api/directory/countries` 需平台会话，支持 `keyword`；`POST /api/internal/directory/countries` 需内部服务凭据，支持 `ifRevision`。响应含 `revision`、`total`、`items`，条目含 `code`、`name`、`englishName`、`alpha3`、`pinyin`、`pinyinInitials`。同版本返回 `notModified`，目录未发布/损坏返回 503，不读取种子替代生产目录。

中国与港澳台沿用国内省市区目录，不列入国外国家候选。国内客户引用行政区代码，国外客户引用国家代码，两组互斥。CRM 使用 `/api/crm/countries` 提供经过权限校验的版本快照，不另维护国家名称。迁移和预览约定见[客户国家地址](../apps/crm/docs/customer-country-address-20261117.md)。

### 通用接入规则

1. 每类基础数据确定一个权威维护服务，管理页和查询接口必须读取相同来源；禁止在其他应用独立维护同义主表、硬编码另一份选项或直连权威服务数据库。
2. 新应用的主体、行政区选择和查询使用上述正式 API。列表保留稳定 ID / 代码及权威拼音字段；历史单据可保留当时名称等业务快照，不将历史快照当作实时目录。
3. 行政区快照缓存必须记录 `revision`。更新版本时整体替换；同一次分页或跨接口加载发现 revision 不一致，丢弃本轮结果并重新读取，避免拼接不同版本。
4. 主体目录实时查询。业务历史引用遇到已删除 ID 时显示已删除/待核实，保留原业务快照，不按同名主体自动补关联。
5. 新增其他基础数据时，在本表登记维护服务、标识、接口和字段披露范围，并补齐读取、鉴权和来源一致性验证。

工商内部接口及权限、字段、快照规则见 [工商查询内部接口](../apps/auth/BUSINESS_REGISTRY_INTERNAL_API.md)。其他应用通过自己的后端调用 Auth，不另建工商主数据来源；业务单据可以保存所选企业快照。

现有业务应用仍按各自工作流接入；这次新增接口不代表已将所有应用的旧目录和销售区域配置迁移完成。

CRM 已通过正式接口维护版本化区域快照，所有省市区候选使用该快照，不使用原 `CrmRegion` 或前端硬编码列表作为回退。CRM 的本地查询、刷新、区域代码及历史迁移见 [CRM 区域目录](../apps/crm/README.md#统一区域目录)。

## 验证

- Auth：`identity_api.tests.test_platform_company_entities`、`identity_api.tests.test_import_platform_company_entities`、`identity_api.tests.test_administrative_region_directory`、`identity_api.tests.test_internal_search_sync_audit`、`identity_api.tests.test_internal_service_credentials`。
- CRM：`crm_api.tests.test_company_entity_directory`、`crm_api.tests.test_company_entities`。
- 桌面管理页：`node --test apps/auth/frontend/tests/company-entities.browser.test.mjs apps/auth/frontend/tests/administrative-regions.browser.test.mjs`；`npm --prefix apps/auth/frontend run build`。

行政区测试验证数据库字段为唯一读取来源、发布版本即时切换、缺失/不完整目录拒绝返回、数据库唯一约束及从旧迁移完整入库；测试环境使用隔离数据库和模拟服务请求，浏览器验证模拟目录发布与失败重试，不读写生产基础数据。

2026-10-14 已发布主体税号搜索与 `all: true` 全量模式。32 项相关后端检查、主体页浏览器回归及前端构建通过；隔离测试以 121 条主体验证全量结果不受 100 条分页上限截断。正式 CRM 服务凭据已核验名称、拼音、完整/部分税号搜索及 6 条主体一次完整返回；已发布后台页面只发一次 `all=true` 请求，名称、拼音和税号过滤通过。行政区名称、拼音、代码查询及版本一致性通过；工商已存身份接口核验通过，未触发外部付费查询。发布前已重新备份并校验 Auth 数据库，临时验证会话已撤销。私有上线记录位于 `.local/deployments/company-directory-search-20261014/`。
