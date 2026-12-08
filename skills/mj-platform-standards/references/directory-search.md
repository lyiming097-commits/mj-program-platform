# 统一目录搜索

员工、公司主体和省市区属于平台级目录。新增或修改这些对象的搜索、选择器、权限候选或本地快照时，使用本规范；普通业务字段搜索不强制套用。

## 权威来源与接口

| 目录 | 权威来源 | 服务间搜索接口 | 标识字段 |
| --- | --- | --- | --- |
| 员工、部门 | Auth 钉钉组织目录 | `POST /api/internal/org/users/search`、`POST /api/internal/org/departments/search` | `userId`、`deptId` |
| 公司主体 | Auth 后台管理的平台公司主体主数据 | `POST /api/internal/directory/company-entities/search` | `id` |
| 省市区 | Auth 数据库发布的标准行政区目录 | `POST /api/internal/directory/administrative-regions/search` | `code` |

浏览器中的 Auth 管理页可分别使用 `GET /api/org/employees`、`GET /api/org/departments/search`、`GET /api/directory/company-entities` 和 `GET /api/directory/administrative-regions/search`。其他 App 不得让浏览器直接调用服务间接口；由本 App 后端携带内部服务凭据调用权威服务。

不要为了统一搜索复制权威主数据或直连其他 App 数据库。公司主体由后台管理独立维护并存储在 Auth，CRM 与其他业务 App 通过接口使用；员工仍归 Auth；省市区记录、拼音与发布版本存于 Auth 数据库，以当前发布的 revision 为准，不读文件作为运行时目录或失败回退。工商企业资料及查询历史也存于 Auth，由 Auth 统一调用外部工商服务；业务应用按正式工商内部接口使用。

## 匹配契约

- 员工匹配姓名、`userId`、姓名全拼和拼音首字母；部门匹配名称、`deptId`、全拼和拼音首字母。
- 公司主体匹配名称、税号、主体 `id`、名称全拼和拼音首字母；支持 `all: true` 一次返回全部当前主体或全部匹配结果。
- 省市区匹配当前级名称、行政区 `code`、名称全拼和拼音首字母。
- 拼音匹配不区分大小写，忽略空格、连字符和英文撇号；例如 `Jiang Song Yang`、`jiang-song-yang` 与 `jsy` 均可匹配“江颂扬”。名称和 ID/代码使用不区分大小写的子串匹配。
- 不拆分汉字与拼音混输，例如 `江sy` 只按普通文本处理，不推断成拼音查询。
- 结果必须继续受调用接口原有的登录、业务权限、启用部门、员工状态和对象范围约束；搜索条件不能扩大可见范围。
- 目录响应和本地快照统一使用 `pinyin`、`pinyinInitials`。它们只用于搜索，不替代中文显示名称。

## 实现选择

优先实时调用权威目录接口。页面因既有工作流已经持有完整快照时可以本地过滤，但快照的每条员工、部门、公司主体或行政区记录必须保存权威接口返回的 `pinyin` 和 `pinyinInitials`，不能只在搜索时临时猜测。

Web 本地过滤复用 `packages/platform-ui/src/directory-search.js` 的 `matchesDirectorySearchKeyword`。调用方显式传入名称、ID、全拼和首字母字段；我司主体管理页可额外使用已获授权的税号字段，不把地址、银行账号等无关字段拼进搜索文本。不得在各 App 中再次实现汉字转拼音；缺少拼音字段时修正权威接口或快照同步。

远程搜索使用防抖和请求序号或取消信号处理过期响应，并提供加载、失败重试和无结果状态。可恢复的搜索词写入 URL `q`；清除搜索不清除页面其他有效状态。

## 最小披露

公司主体内部搜索只返回 `id`、`companyName`、`pinyin`、`pinyinInitials`，不得返回税号、银行、账号、地址、电话等管理资料。后台管理通过 Auth 的 `/api/directory/company-entities` 接口维护全部资料，并独立校验平台后台管理权限。CRM 等已登记业务服务通过受控 `/api/internal/directory/company-entities/profiles/search`、`profiles/get` 只读接口获取合同/财务需要的主体资料，各业务 App 再校验本应用用户权限；不能通过 CRM 修改主数据。

员工和部门内部搜索继续遵守 Auth 的启用部门裁剪、在职/账号状态过滤与 `orgRevision` 约束。省市区目录不包含业务销售区域、负责人或权限信息；业务 App 自己维护的区域配置不得反向覆盖国家标准目录。

接口字段、版本与旧数据迁移步骤见 [平台基础数据查询接口](../../../docs/PLATFORM_BASE_DATA_API.md)。CRM 旧主体表只用于一次性迁移和审计，不是运行时目录，也不作接口失败的回退来源。
