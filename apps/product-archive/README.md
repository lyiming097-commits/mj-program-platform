# 产品档案

2026-12-03 桌面产品列表的新版视图管理已进入[统一预览](https://oa.hzmaijie.com:4433/__preview/start?app=product-archive)。同一抽屉管理当前公有视图的名称、列表字段和详情字段。整行排序即时保存，新视图即时新增且默认隐藏、字段全关。支持显示切换和删除，各域至少保留一个可见视图。接口沿用各域 `/product-list-views/`，以 `capabilities.lifecycle` 返回功能状态，按视图版本和列表版本拦截并发覆盖。加载最新列表时，只有当前视图本身发生变化才需要确认是否放弃草稿。

2026-12-03 已发布配套后端 `product-view-lifecycle-20261203-064432`，执行 `0099_product_view_lifecycle`。八个产品域均通过服务端接口检查，统一预览可使用新增、隐藏、删除和排序。旧客户端仍可读取可见视图和保存已有配置。正式前端仍使用 `product-views-20261202-073619`。数据库、旧镜像、源码及附件增量备份和上线核对记录见 [发布归档](../../backups/apps/product-archive/product-view-lifecycle-20261203-064432/)。

2026-12-02 发布前深度复查修复八类问题，覆盖分类迁移边界、跨域及事务回滚附件保护、媒体并发撤权、商城分页完整性与父级归属、视频树键盘焦点。最新两个生产快照在隔离环境联动验证通过，生产尚未部署。见[复查及验证记录](docs/module-category-bug-audit-20261202.md)。

2026-12-02 已完成本轮分类与字段调整的源码及隔离验证，**尚未正式发布**：移除字段管理并启用全部现有字段开关，保留真实字段权限；域内统一为一级／二级／三级分类；介绍资料用默认展开的树维护，每个节点只展示自己的视频；移除全部默认分类，数据优先迁入同级排序第一项，没有同级则归上级，下级留空。有产品（含回收站）或介绍资料的分类禁止删除。迁移演练保留 1,086 条产品，移除 264 个默认分类、迁移 172 条产品，其他产品字段及参材/BOM不变。商城全层视频配套同轮修改，均暂不部署。见[本轮说明与验证](docs/module-category-settings-20261202.md)。

2026-12-01 16:54（北京时间）产品域拆分深度复查补丁已发布，后端 `domain-audit-20261201`：修复旧入口的域权限、价格路由与审批缓存、异常请求及旧 BOM 聚合兼容。53 项候选 PostgreSQL 回归、108 项扩展价格测试、6 项浏览器回归、11 个真实调用方复测通过；前端及数据库结构保持此前发布版本。见[深度复查与发布记录](docs/product-domain-deep-audit-20261201.md)。

2026-12-01 16:26（北京时间）产品域独立拆分已正式发布，前后端版本 `domain-split-20261201-081608`，生产迁移 `0095` 已完成：产品清单下固定八个域，各域独立产品/分类/字段/权限/价格设置及物理数据表；移除产品域层的默认分类，参材保持共享，BOM 继续由独立物料管理接管。1,086 条产品及 16 类业务数据逐字段核对零差异、80 份配置一致，11 个真实调用方的接口及前后端健康检查通过。见[正式发布记录](docs/product-domain-release-20261201.md)和[实现说明](docs/independent-product-domains-20261201.md)。

同日完成[接口与并发复查](docs/product-domain-integration-review-20261201.md)：修复外部新增/商城临时产品转正的域配置、跨域校验、公共参数历史及并发写入问题；原内部接口地址、全局 ID 和服务鉴权保留。上述修复已随产品域拆分发布；最终候选 40 项 PostgreSQL 回归、独立 BOM 并发用例、转正与域间并发演练通过。

2026-11-30 发起阶段预览调整：“BOM核定”改名为“价格申请”，发起弹窗右上角下拉单选本次身份，仅列当前账号有权选择的阶段。价格申请提交后进入价格审核；以价格审核身份提交即完成本级并进入价格发布；以价格发布身份提交进入待发布，仍由明确的“价格发布”操作写入正式价格。同人兼任按本次选择流转，已在审批或已结束记录保持原状。前后端代码同步调整，本轮尚未正式部署；统一预览继续连接真实API，新流转在配套后端部署后生效。见[阶段说明](docs/price-change-stage-products-20261130.md)。

2026-11-30 15:49（北京时间）已正式发布生产排程物料接口最小补丁，后端版本 `material-feed-403-20261130-073105`，前端保持 `price-ignore-20261130-072445`。生产排程正式读取由 403 恢复为 200，首次完整同步 11,778 条有效自制物料，10,805 条保留待补单位；没有扩大其他目录接口权限或新增迁移。见[发布及核对记录](docs/material-feed-403-release-20261130.md)。

2026-11-30 15:33（北京时间）已正式发布：本轮价格修改前后端版本为 `price-ignore-20261130-072445`，`0094_price_change_product_ignored` 已执行。“忽略修改”可由当前价格发布人操作，结束本次申请并保留正式价格；阶段名称、完整列表、三个发布按钮、未改留空及透明输入框一并上线。正式入口与统一预览继续使用同一真实 API。详见[本轮发布记录](docs/price-ignore-release-20261130.md)。

2026-11-30 预览调整：外层价格阶段仅保留“价格审核 / 价格发布”，默认进入价格审核；原“A0确定”的阶段、状态、人员配置及备注名称统一为“价格审核”。“BOM核定”保留为发起弹窗中的发起阶段，原有发起稿可从“草稿箱”打开，逐产品保存、提交及未保存保护继续生效。前端29项单测、新版5项浏览器和原流程7项代表回归通过，后端命名66项回归通过；该调整已进入统一前端预览，所需后端命名及正式前端已随15:33版本发布。

同轮预览排版调整：价格流程表的“产品”冻结列收窄到184px，仅放图片、名称及变更数量；型号、产品域、金蝶编码拆成独立滚动列，来源流程、发起人、状态及申请记录移入“申请信息”。只读备注改为标签与内容同行，阶段操作并排显示，短表多余宽度不再撑大各字段。1440px及1024px浏览器布局检查、生产配置前端构建通过。

空列表也保留当前阶段完整表头：价格审核显示BOM及A0列，价格发布显示完整价格列；字段按可访问产品域及现有字段权限确定，“暂无产品”放在表头下方。阶段表格已去掉左右各12px的额外内边距。

阶段产品主表及草稿箱取消翻页，完整显示当前阶段与筛选条件下的产品，底部保留总数和未保存状态，数据较多时在表格内部滚动。沿用已上线的真实分页接口读取完整结果，所有页成功后统一更新；加载失败或数据在读取中变化时保留当前内容并提示重试。

价格发布待处理行改为横排“价格发布 / 忽略修改 / 重置”三个按钮，不再单独保存、退回或撤回。价格发布一次提交本行当前修改并直接发布；忽略修改结束当前申请、保留正式产品及发布版本；重置只恢复进入本阶段时的数字和系数，保留链接、成本说明、前序备注及其他行的编辑。新接口返回字段权限过滤后的阶段输入，旧接口可从真实审计记录恢复；来源流程的待发布详情只读。此调整已配套发布后端及`0094_price_change_product_ignored`状态约束迁移，接口已返回`canIgnore`，按钮按真实权限启用，统一预览继续使用真实API。

阶段主表的“修改后”数值、系数和毛利率与原值相同时默认留空；点击数值框可回显并选中当前值。删除数值也表示取消该字段修改，计算和正式发布保留原值；若上阶段已提交该字段修改，发布补丁显式恢复原值。填写`0`仍为有效修改，无效数字继续拦截。价格表数字输入框保留边框，仅底色透明并融入单元格背景；编辑时保留焦点边框，无效输入仍显示红框，升降变化由整格颜色和箭头表达。发起弹窗、草稿箱、历史与说明文本保留各自原有编辑规则。

2026-11-30 10:45（北京时间）已正式发布：价格修改主表按“BOM核定 / A0确定 / 价格发布”三个阶段展示，一产品一行，同阶段重复申请归并。同批产品可独立保存、审批和发布，来源批次及历史保留，已发布新版本保护正式价。审批人可修改有权限的价格，备注按阶段保留。前后端版本为 `price-stage-products-20261130-023243`，已执行 `0093_price_change_product_queue`，原有 1 条待发布流程回填为 3 条产品记录，正式产品价格保留。统一预览继续连接正式 API。详见[发布记录](docs/price-change-stage-products-release-20261130.md)和[阶段产品说明](docs/price-change-stage-products-20261130.md)。

2026-11-27 17:48（北京时间）已正式发布：合作设备统一使用标准 BOM 价格字段，默认 A0 系数为 `1`，A0 精确等于 BOM。76 条原导入独立 A0 已迁入 BOM，当前旧字段及两列基础价已移除；全部 1086 条产品自动价、A1 手工价保持一致，其余 1010 条产品保持原样，历史证据保留。后端 213 项、前端单测 50 项、正式编译产物浏览器 6 项和配置构建通过；前后端版本为 `cooperative-bom-unify-20261127-093153`，已执行 `0092_cooperative_a0_to_bom`。见[正式发布记录](docs/cooperative-bom-unify-release-20261127.md)及[规则与验证记录](docs/cooperative-bom-a0-default-20261127.md)。

2026-11-27 17:48（北京时间）同版正式发布：价格流程抽屉改为一产品一行的分组表格；阶段统一为“BOM核定 → A0确定 → 价格发布”，兼任人员可选择有权限的发起身份，草稿保留选择，提交时重新校验。按阶段展示价格列，BOM与A0备注分别保存并向后流转；备注说明和操作冻结，价格列紧凑且表头、数值不换行。配套前后端及 `0091_price_change_entry_stage` 已上线，统一预览继续使用同一真实 API。仅更新产品档案两容器，其他 114 个现存容器的 ID 和镜像保持不变。见[阶段表格及备注说明](docs/price-change-flows-table-stages-20261127.md)。

2026-11-27 11:58（北京时间）已正式发布：桌面“价格修改”改为**一行一条流程、一个流程包含多个产品**。可统一配置发起人员，一级、二级审批人各一位；审批人也可发起，二级审批人发起时跳过一级，仍需明确通过二级审批才整批发布。允许修改 BOM 价格、各级系数、A1 手工价、BOM 链接和成本说明，计算价格继续自动生成。支持草稿、退回、撤回、重新提交及变更前后对照；发起与详情采用右侧抽屉，无需填写标题和变更说明，选入产品按左图右侧价格字段的卡片直接编辑；各级系数／计算价统一按行对齐，变更后才显示原值，链接与成本说明置于底部。选择产品使用居中大弹窗，沿用产品列表的产品域及二／三／四级分类列和表头筛选，支持跨分类、跨页多选。手机入口保持现状。前后端版本为 `price-change-flows-20261127-035108`，详见[正式发布记录](docs/price-change-flows-release-20261127.md)及[流程操作说明](docs/price-change-flows-preview-20261127.md)。

生产已执行迁移 `0090_price_change_flows`，新增流程、配置及审批三张表；新流程配置初始为空，需由管理员在“流程设置”中配置可发起人员及两级审批人，本轮未代为设置。按用户后续明确要求，新版“价格修改”已去掉模拟分支：[统一前端预览](https://oa.hzmaijie.com:4433/__preview/start?app=product-archive)刷新后与[正式入口](https://oa.hzmaijie.com:4433/product-archive/)共同读取并保存真实设置、流程和审批，沿用真实账号权限及审计，无需退出预览。此前内存模拟记录仅作为历史验收保留，不自动写入生产。新流程独立保存；旧版共享草稿、阶段队列及历史版本保留，不自动迁移或合并为新流程。以下历史发布记录仍对应各自发布时的版本。

2026-11-24 18:08（北京时间）已正式发布字段层级修正：“测试文件”位于“生产资料”卡片内、原理图下方，合并独立卡片和侧边导航项；查看、编辑和关联产品详情一致，多附件功能保留。前端版本 `test-files-nested-20261124-180634`，后端及数据库保持原版本，见[发布记录](docs/test-files-production-section-preview-20261124.md)。

2026-11-24 17:59（北京时间）已正式发布生产资料及开发资料附件：生产资料新增“测试文件”，其后新增同级“开发资料”页签及附件字段，均支持多附件上传；详情恢复原理图，列表仍隐藏原理图列。前后端版本 `material-files-20261124-175148`，数据库迁移至0089，备份及上线校验完成。见[发布记录](docs/material-files-release-20261124.md)。

2026-11-24 17:18（北京时间）已正式发布“生产资料”页签（原“开发版本”），该视图的列表和详情隐藏“原理图”。仅更新前端，保留原数据及权限；版本为 `production-materials-20261124-171435`。见[发布记录](docs/production-materials-release-20261124.md)。

2026-11-18 10:46（北京时间）合作设备分类数据调整、默认分类及删除转移已正式上线，前后端版本为 `partner-categories-20261118-023322`，数据库迁移至 0088。显示类、音频类、录播类、网络类按确认的细项建树，人工智能分支保留；每层固定末尾默认分类，删除分类时产品转入同级默认分类，回收状态保留。前面的价格流程、备注、勾选与说明书二维码均已核对保留。见 [本轮发布记录](docs/partner-categories-release-20261118.md)。

2026-11-17 15:55（北京时间）四级分类、回收站分类删除和恢复修复已正式上线，前面的价格流程、备注、勾选提交与说明书二维码改动均保留。前后端发布为 `category-all-20261117-074703`，数据库已迁移至 0086；见 [本轮完整发布记录](docs/category-all-release-20261117.md)。

2026-11-17 10:32（北京时间）本轮价格流程交互与说明书二维码已正式上线，仅更新前端；见 [发布记录](docs/price-manual-release-2026-11-17.md)。

2026-11-15 12:38（北京时间）入口 HTML 禁缓存配置已正式发布，补齐内部回退路径。覆盖首页、子路由及 304 响应，JS/CSS 内容指纹缓存保留，公网检查通过。范围和证据见[入口缓存策略](../../docs/operations/frontend-html-cache-policy.md)。

合作设备统一使用「商品 → 具体产品／型号」：商品管理中合作设备使用主推、次推、备选、待评估四项（033 已发布），其他域保留原五项；原产品资料与编号保留。整理规则、预览维护命令及验证见 [合作设备商品归属](docs/cooperative-commodities.md)。

新增或导入合作设备后，按明确的独立产品 ID 执行只读归属验收：`python3 apps/product-archive/scripts/check_partner_commodity_coverage.py --product-ids <产品ID> <产品ID>`（仓库根目录）。缺失时返回非零，保留现有品牌系列规则；这是人工验收入口，不是自动导入钩子。2026-11-23 已补齐商城缺失的 35 条独立商品关联，见 [执行及恢复记录](../maijie-mall/docs/operation-log/records/MJ-20261123-007.md)。

归属维护命令的限定ID、保留卡片名称/型号及只读验收参数已由 [MJ-20261123-008](../maijie-mall/docs/operation-log/records/MJ-20261123-008.md) 正式发布到产品档案后端；正式35条检查缺失为0，原业务数据和权限保留。

2026-11-13 为采购首次安装补齐只读物料同步接口 `GET /api/internal/product-catalog/materials/`，仅允许经 Auth 验证的 `procurement-management-backend`，支持物料 ID、增量窗口和签名分页，包含废弃墓碑。该接口以线上镜像为基线独立发布，无数据库迁移；见 [采购安装及验证记录](../procurement-management/docs/deployment-20261113.md)。

2026-11-13 16:39（北京时间）已补齐采购读取产品目录及 BOM 的服务白名单，原 403 问题已修复。仅追加目录访问配置并沿用原线上镜像重建后端，未更改业务代码、数据或产品创建权限；真实 BOM 的 465 个节点、5 层结构及采购读取链路已验证，见 [采购 BOM 服务授权发布记录](docs/procurement-bom-service-access-20261113.md)。

标准版组合屏 `IWCP-D2410MD02` 的商品归属可用 `configure_standard_lectern_display` 核对，默认只读预览，`--apply --operator '实际维护来源'` 执行幂等绑定并记录操作历史；核对型号、分类及成熟状态，冲突时停止。2026-11-02 已补齐商品 126，商城通过原目录同步读取；安卓拟淘汰型号保持不变。详见 [商城屏幕型号选择及维护记录](../maijie-mall/docs/screen-variants.md)。

讲台显示屏隐藏字段 `ProductArchiveProduct.screen_count` 保存单屏（1）／双屏（2），不进入字段设置或普通产品编辑；普通编辑不会覆盖它。内部产品详情的 `optionalGroups[].items[]` 附加 `screenRole=display|bracket` 和 `screenCount=1|2|null`，支架屏数复用“讲台屏幕支架”商品现有“屏幕数量”属性。未配置屏数的显示器在已选支架时不参与匹配。迁移 `0072_product_screen_count` 后执行 `python manage.py configure_lectern_screen_counts` 预览，`--apply` 原子回填经金蝶代码、型号和分类核对的 8 款显示器；两款组合屏及两款 21.5 寸双屏为双屏，其余四款为单屏。命令幂等，输出前后值供发布审计，不改其他产品。

本目录是从旧系统迁移出的独立产品档案应用，包含：

- 产品清单、产品分类、价格及资料字段
- 共有参数、产品独有参数、敏感词
- 产品证书、附件上传、受签名保护的文件访问
- 产品资料的介绍视频附件支持 MP4/WebM（单文件不超过 40MB），使用独立字段权限；产品动画仍是网址字段。
- “设置 / 分类介绍资料”按模块及各级分类独立维护多条介绍视频（本轮任意层级支持待发布）（最多12条），每条可编辑标题、纯文本正文，并通过上移/下移设置播放顺序；不再提供分类介绍文件入口。与单个产品的视频、附件互不关联，只有产品档案权限管理员可修改，其他已登录用户可读取。
- 分类视频支持 MP4/WebM、单个不超过 40MB。上传、替换和删除即时生效；文字和顺序点击“保存文字和顺序”生效，未保存离开会提醒，提交中不能离开。所有写入需提交分类资料 revision；分类改名、排序不清空资料。旧单视频和旧文件数据及读取接口保持兼容，不删除已有文件。
- 分类媒体通过 `/api/product-archive/categories/<分类数据库ID>/media/` 下的稳定视频/文件地址供商城同步；访问时按当前分类引用校验并要求 Auth 登录，不能向商城持久化一小时过期的签名附件 URL。下线资料的实体文件由孤儿文件清理命令在 24 小时后清理。
- 产品、参数、证书回收站及操作历史
- 各产品域独立维护字段权限，按部门或人员分配隐藏、只读、编辑权限；本轮移除域级字段启用开关，现有字段默认全启用（待发布）

桌面详情的“说明书”区块在每个网址的“复制网址”左侧提供“二维码”。点击后在本地生成该网址的二维码，打开图片预览并自动将 PNG 图片复制到剪贴板；复制失败时保留图片，允许重试或下载。覆盖产品详情及关联产品详情的产品说明书、安装调试说明书、使用说明书，沿用字段查看权限；无网址或“不准备提供”时不显示网址操作。手机页面保持原样。
二维码浏览器回归见 `frontend/tests/manual-qr.browser.mjs`，使用 mock API、真实 PNG 剪贴板和独立解码器验证。通过 `PRODUCT_ARCHIVE_TEST_URL` 指定 Vite 地址、`PLAYWRIGHT_MODULE` 指定 Playwright、`QR_DECODER_MODULE` 指定测试用 `jsqr` 模块路径；解码器不随应用打包。

编辑产品参数时，绑定已有共有参数会使用共有参数库的当前内容。同一产品曾解绑过该参数时，重新启用原关联，保留其内部编号和历史；不会新增重复关联，也不会改动其他产品的参数。批量绑定与插入顺序在同一事务中保存，任一项失败均回滚；已存在的有效绑定仍会拒绝重复提交。
桌面“编辑参数”表不再有整表保存：新增和绑定在各自弹窗确认时写入，删除/解绑在二次确认后写入，拖拽排序在放下时写入。提交中禁止关闭，失败会提示并恢复顺序；单条参数内容仍在参数详情中单独保存。
已有共有参数的“关联产品”独立自动保存：气泡解绑和恢复、多选框勾选和取消勾选立即提交，只更改关系，不提交未保存的参数文字。解绑气泡变灰，可再次点击重新绑定；失败维持原关系并提示。新建参数仍需先完成新增，参数文字继续由详情页单独保存。
独有参数可在参数详情中确认升级为共有参数，保留原产品参数编号、内容和排序，再按需绑定其他产品；共有参数不可降级。升级前须先保存或取消未保存的参数编辑。

桌面产品编辑中的选配组支持在删除按钮左侧上移、下移。移动整组时保留其产品、数量、选择方式和必选设置；新增组默认在末尾。顺序随产品保存，取消恢复，未保存离开会提醒，保存中禁止移动。详情、选配维护及内部接口沿用同一组顺序。

## 已部署旧版价格流程（历史实现）

本节保留此前共享草稿与三阶段队列的历史实现，包括旧版接口、通知和历史预览行为。2026-11-27 桌面“价格修改”已切换为新流程；旧数据及接口保留兼容。新流程的人员设置、审批规则、接口及预览边界以[本轮说明](docs/price-change-flows-preview-20261127.md)为准，正式状态见[发布记录](docs/price-change-flows-release-20261127.md)，旧配置不会自动成为新流程配置。

旧版桌面产品清单在“生产资料”后新增“价格修改”视图。表格字段、分组表头和详情配置从价格审核独立硬复制；不引用价格维护/价格审核的页面或字段数组，不受价格审核个人隐藏列影响。不包含只看未阅、BOM变动气泡/历史、A1提议或审核设置，手机入口保持原样。

桌面产品清单移除“价格维护”“价格审核”两个旧视图入口，价格调整统一从“价格修改”进入，保留三阶段价格流程。手机原有入口保留；从手机旧价格视图切换到桌面时回到产品列表，不停留在已移除的视图。

“价格修改”使用独立的共享价格草稿：编辑后点击“保存”只保存到 `product_archive_price_modification`，不改变产品修订号、正式价格、BOM变动历史或跨应用目录。刷新、翻页及切换视图后仍可读取已保存草稿；未保存编辑继续受到离开保护。原价格列保持只读，各价格、系数及计算结果旁增加“修改后”列；进入编辑时默认带入正式值（已有草稿则带入草稿），只在新列编辑。只读状态下，新列仅显示实际变化的值，未修改或改回原值均留空；清空原有数值显示“清空”。参考价及毛利率在新列预览计算结果，原列保持正式值。修改值与原值比较：上升显示绿色“↑”，下降显示橙色“↓”；清空或原值为空时不显示方向箭头，发布后正式列更新，新列清空。操作列使用纯文字按钮，平时显示“标记提交、编辑、备注”，价格编辑时显示“保存、取消、重置”，正在编辑行的备注按钮隐藏，保存或取消后恢复，不显示价格状态或发布操作。重置仅把本行有编辑权限的字段恢复为正式值，保留编辑状态，点击保存后清除相应差异；取消恢复上次保存的修改值。详情只展示正式档案，不提供绕过草稿的编辑/新增/删除入口。

草稿及待核验提交使用产品域和手工价格/系数的独立基准，名称、参数、图片、BOM链接、成本说明等资料更新不会造成长期草稿冲突，等价数字格式也不触发冲突。旧版基准仍与正式档案一致时可直接使用；旧版基准已过期或正式价格确实变化时，保留草稿，可在主表或“提交核验”预览表格点击“编辑”，对照最新正式价格核对后点击“保存”，再确认“确认核对并保存”。即使输入值没改动，也可完成重新核对。此操作只保存草稿，不写正式价格；须拥有全部草稿差异字段的编辑权限，并明确提交这些字段的核对结果。请求仍严格校验草稿及正式产品修订号，核对期间再发生变化会返回冲突并保留输入，不自动重试；核对和审计在同一事务保存。

桌面价格流程使用二级页签：**价格修改 → 价格校验 → 价格审核**。本视图不提供回收站，每个阶段右上角可查看负责人，系统管理员可按部门（可含任意层级子部门）、指定人员设置负责人，并从具体人员中剔除或恢复成员；所有产品域共用一套三阶段配置。部门和人员使用 Auth 稳定 ID，名称由服务端权威目录补全，支持名称、编号、全拼、首字母搜索。界面分别展示配置来源、已剔除人员及最终生效人员和来源；部门与指定人员合并去重，剔除优先。部门成员按每次请求的当前 Auth 目录动态计算，不用保存时的扁平名单作长期授权。负责人可编辑、提交其负责阶段，系统管理员可处理全部阶段；原产品域访问与字段 hidden/readonly/edit 权限继续独立生效，负责人身份不扩大域或字段权限。完全未配置来源和剔除规则时，价格修改沿用原字段编辑权限，价格校验和价格审核由系统管理员处理；已配置但最终无人时，仅系统管理员可处理。配置同时检查配置 revision 与 Auth orgRevision，冲突保留选择并要求重新加载核对；配置及审计同事务保存，代理按当前有效用户判断。

三个阶段默认都显示完整产品目录，可以主动编辑价格、选择没有价格变化的产品，前两个阶段可填写本阶段备注。保存只保存本阶段内容，不自动加入待交接清单。序号后新增左侧冻结列“是否提交”，已标记的产品显示蓝色“提交”气泡，未标记留空；图片、名称等已有冻结列的偏移随之调整。每行“编辑”左侧显示蓝色“标记提交”，点击后加入**本阶段提交汇总**，按钮变成红色“取消提交”；取消只移出本次汇总，保留已保存价格和备注；上一级交来的产品自动加入汇总。移除“只看下级提交”，收到的产品与本阶段主动加入的产品统一处理。工具栏移除“历史版本”和刷新按钮，新增默认不勾选的“只看提交”复选框：勾选后筛选当前阶段已标记提交的产品，沿用当前产品域及名称、型号等筛选条件，跨全部分页计算数量和分页；切换阶段后按新阶段标记筛选。取消提交后该行即时移出筛选列表；取消勾选恢复完整目录。切换筛选会保护未保存编辑；只读账号也可筛选有权查看的标记，不获得操作权限。筛选目录每批读取500条，超过一批时最多3个并发请求；相同筛选条件的目录在当前工作区复用30秒，翻页不重复扫描，显式重新加载可使缓存失效。提交标记和草稿修订号每次重新读取，按每批最多100个产品并发读取；预览中的空提交清单直接返回，提交仍实时验证完整批次。

自制设备的第一阶段显示为“BOM价格确认”，价格列只保留“BOM价格”和“修改后BOM价格”，隐藏 A0 起的价格、系数及毛利率，保留产品基础信息、BOM链接和成本说明。本阶段左侧冻结列改为“选择”，未勾选显示灰色复选框；勾选即加入本阶段提交清单并直接启用该行“修改后BOM价格”，支持同时勾选多行。移除行内编辑、标记提交、保存、取消及重置按钮；无论是否勾选均保留备注按钮，可打开浮窗填写并自动保存；备注和BOM价格串行保存，保留各自修改。BOM价格停止输入600毫秒后自动保存，连续输入串行保存；取消勾选、切换及提交前补存最后的修改。普通自动保存只写BOM价格，其他价格草稿和备注保留；取消勾选只移出提交清单，不撤销已保存价格。保存失败保留输入并阻止带着未保存内容离开，可重试、重新加载核对或放弃未保存修改。右上角保留橙色“提交BOM修改”：点击补存当前价格和备注、自动勾选“只看提交”，并打开居中的“确认提交BOM价格修改”弹窗；确认后读取当前域全部已标记产品并直接交给价格校验，不再经过汇总页。取消或按 Escape 不提交，列表仍按已勾选状态筛选。沿用完整批次及修订号校验，弹窗和提交不等待后台筛选目录加载，成功后再加载价格校验列表。没有已标记产品或正式价格已变化时提示先处理，不执行提交。其他产品域的价格修改及价格审核保留完整价格列；价格校验和价格审核沿用“提交汇总”。

价格校验的列表和提交汇总仅显示到 A1 价格：保留 BOM、A0、A1 的正式值及修改后列，隐藏毛利率及其后的业务员、经销商、预算、市场价格、BOM链接和成本说明列，保留基础资料和操作列。左侧冻结列改为“选择”复选框，直接绑定本阶段提交标记；下级提交且仍在本阶段清单中的产品自动勾选；页面初次加载时确定置顶成员，在当前产品域及筛选范围内跨分页置顶，组内保持目录顺序。勾选或取消仅保存提交标记并同步本行最新修订号，不重新加载整表，保留当前行位置、滚动位置和焦点。置顶成员在本次页面会话内保持不变，浏览器刷新后才重新计算；翻页、筛选和提交汇总往返不因本次勾选改变置顶顺序。取消勾选移出提交清单，保留已保存价格和备注；“只看提交”中静默移除并补齐当前页，保证翻页不漏产品；提交汇总中原地移除取消的行。仅查看账号不可更改选择。移除校验行内重复的标记/取消提交按钮，编辑、保存、取消、重置及备注沿用原流程；重置只处理可见的 BOM、A0、A1 字段，隐藏价格草稿保持原值。置顶与“只看提交”共用目录缓存，每次重新读取提交标记；当前域没有下级待提交产品时直接按普通分页加载，不扫描全目录。

原提交汇总流程：价格修改的汇总包含当前产品域所有已选产品，跨分页且不受搜索或分类筛选限制；价格校验、价格审核的汇总合并当前账号可管理的所有产品域。汇总中可以逐行“取消提交”，也可编辑价格及前两个阶段的备注，编辑时仍提供保存、取消、重置。移出只取消本批次选择，保留产品和已保存内容，可回到全部产品重新加入。“返回全部产品”（已勾选“只看提交”时显示“返回筛选列表”）退出汇总，不撤销已保存操作。

汇总中的最终按钮依次为“确定提交核验”“确定提交审核”“确定发版”。前两个将本次完整汇总交给下一阶段，正式价格不变；最终发版只发布审核阶段汇总。没有价格变化的产品也可以流转，但不生成空价格版本。保留未加入汇总的本阶段内容及后续未交接草稿；最终发版后正式列更新，已发布修改列清空。未保存保护覆盖阶段切换、产品域、分页、重新加载、负责人抽屉、主导航及刷新；编辑未结束不能确认提交或发版，写入中禁止重复提交和离开。

价格流程的正式提交会通过统一钉钉机器人提醒下一阶段的全部已配置负责人：确认提交核验后提醒价格校验负责人，确认提交审核后提醒价格审核负责人。按提交时的部门实际成员与指定人员合并、剔除后保存收件人快照，每批每人一条，重叠人员去重；提交人同时为下一阶段负责人也会收到。未配置负责人时不发送，不自动扩大到全体管理员。提醒只包含阶段、提交人、产品数量和处理入口，不携带价格明细；入口沿用登录和产品域、字段权限。电脑端 `/product-archive/?priceStage=validation|approval` 直接打开对应阶段的完整产品表，手机保持原页面。

价格审核右上角新增独立的“发版通知人”，系统管理员可以选择部门及子部门、指定人员，并剔除或恢复成员，所有产品域共用；其他账号仅查看配置来源及生效名单。人员目录、配置 revision、组织 orgRevision、保存取消和未保存保护沿用负责人设置，单独保存通知人不修改三阶段负责人，旧负责人更新请求也保留通知人。通知人仅接收提醒，不授予价格修改、校验或审核权限。确认发版成功并产生实际价格版本后，按本次发布时的部门实际成员与指定人员合并、剔除后保存通知快照；跨域多版本、多产品合并为一批，每人一条钉钉提醒（含发版人、实际变动产品数、版本数及产品档案入口，不含价格明细）。没有配置通知人、发布失败或全部重置为原价时不发送；通知记录与正式价格、版本和审计同事务提交，沿用后台独立投递及原 UUID 恢复机制。迁移 `0078_price_release_recipients` 增加独立通知人配置与发版通知类型；`0079_price_workflow_scopes` 增加部门/人员/剔除来源，将原有负责人及通知人原样迁入指定人员，保留配置修订号。目录读取失败时，相关提交或发版整体回滚，避免业务成功却漏掉部门通知。统一前端预览仅在内存模拟通知人配置和发布，刷新清空，不产生真实通知。

保存草稿、行内加入/移出汇总、预览、取消、提交冲突和失败不发送提醒；统一确认交给下一阶段时才按整批发送。通知记录与业务提交、审计同事务写入，事务回滚不留提醒；后台独立发送，不阻塞或回滚已成功的价格提交。每个接收人单独发送，失效账号不影响其他人。通知 UUID、正文及人员固定，超时/重启先查询原编号，仅在确认不存在时复用原请求重试；明确失败、部分失败和不确定终态不自动生成新通知。平台返回受理不表示用户已读，发送详情可在 Auth 机器人历史按“产品档案”查看。

上线需迁移 `0077_price_notifications`，后端以 `python run_services.py` 同时监管 Gunicorn 和 `dispatch_price_notifications`；任一退出会结束容器以便重启，停止时清理两个子进程。通知调度每两秒检查已提交的待发记录，恢复查询退避至最多五分钟。运维可执行 `python manage.py dispatch_price_notifications --once --limit 100` 处理已保存提醒。默认入口为正式产品档案地址，可用 `PRODUCT_ARCHIVE_PUBLIC_URL` 配置。统一前端预览仍只操作页面内存，不产生真实通知。

提交校验校验当前域完整候选集合、草稿 revision、正式产品 productRevision、旧提交 submissionRevision 及草稿基准。提交审核及发版分别校验当前账号可管理域的**完整阶段提交汇总**、队列 revision、正式产品 productRevision、价格基准、阶段负责人及全部变动字段编辑权限。正式价格发生变化时，需要逐行对照最新价格编辑并明确确认核对后保存，不能只刷新绕过。所有校验先完成再写入，队列移交、正式价格、BOM变动历史、操作审计及按域生成的版本快照均在相应单次事务完成，任一失败全部回滚。队列另存提交时的工作草稿快照 `draft_price_info`，后续阶段改价不会让原工作草稿重复入队；最终发布保留未提交的新草稿变化，避免反向撤销校验或审核的改价。

三个价格阶段的每个产品行右侧提供“备注”按钮，已有可查看的备注时按钮高亮，不显示图标或数量。价格修改、价格校验各维护一条备注（最多2000字），点击后打开按钮旁的浮窗，直接进入编辑态并将光标放在内容末尾；停止输入 600 毫秒后自动保存，中文输入法组词期间不保存。可以继续输入，保存请求串行使用最新修订号；关闭、Escape、点击外部或切换页面前补存最后的修改，保存成功后浮窗保持打开。清空自动删除本阶段备注；前面阶段的备注只读。价格校验浮窗在本阶段输入区上方固定保留上一阶段的只读备注区，有内容时展示原文、填写人及时间；无内容时仍保留空白区域，不显示虚构内容或填写人。价格审核点击“备注”打开按钮旁的只读浮窗，分别显示价格修改和价格校验的内容、填写人及北京时间，空阶段显示“暂无备注”，不提供审核备注输入。浮窗支持点击外部、Escape 和关闭按钮关闭，长文可滚动；历史版本中的已有备注仍保留。备注按产品和阶段独立保存，保存不移交，显式提交时连同价格一并交给下一阶段；仅写备注也可提交。已有本阶段备注的接收记录受到覆盖保护，不能被上级再次提交悄悄覆盖。价格重置保留备注，备注需要单独清空保存。

备注沿用产品域访问、阶段负责人和价格字段编辑权限；无编辑权限仍可查看已收到的备注。服务端只接受当前阶段的文本，填写人及时间由服务端记录；与价格编辑共用 revision，冲突和网络错误保留输入并显示重试及放弃修改入口，不静默覆盖他人的备注；保存失败时阻止关闭和离开，刷新仍有未保存提醒。只保存备注不会把已过期的价格草稿重新标记为已核对。确认发版时备注进入版本的产品快照，备注本身不写入正式产品档案；无价格变动时不生成空价格版本，但操作审计保留备注。尚未提交的新备注在其他已提交内容发布后继续保留。迁移 `0083_price_stage_remarks` 为既有草稿及阶段记录补空备注，不修改价格。统一前端预览完整模拟填写、传递和历史查看，正式构建使用真实接口；旧后端缺少备注能力时阻止备注保存并保留输入。

桌面价格流程已移除历史版本入口，已有版本数据和查询接口保留。历史查询按产品域分页，每页20条，展示版本号、发版时间（北京时间）、发版人和产品数。详情沿用只读 Excel 表格，只有实际变化的“修改后”列显示值，没有变动的列留空。快照保存在 `product_archive_price_release`，包含当时的产品简称、型号、分类及价格，后续发版或删除产品不会覆盖旧版本。历史查询沿用当前产品域访问权限与字段可见权限，不提供回滚或删除入口。

接口：

- `GET /api/product-archive/price-modifications/?productIds=1,2` 批量读取当前页草稿（最多100个）；`GET/PATCH /api/product-archive/products/<id>/price-modification/` 读取及保存。保存需草稿 `revision`（首次为 `""`）和正式产品 `productRevision`，仅接受可编辑的 `priceInfo` 数值字段。
- `GET /api/product-archive/price-submissions/?productDomain=...` 读取当前域已加入提交汇总的产品；`POST /api/product-archive/price-submissions/` 提交 `{productDomain, items:[{productId, revision, productRevision, submissionRevision}]}`，首次 `submissionRevision` 为 `""`。
- `GET/PUT /api/product-archive/price-workflow/settings/` 读取/设置三阶段负责人及发版通知人。GET 返回 `ownerScopes`、`releaseRecipientScopes`、带来源的 `members` 及兼容的解析后 `owners`、`releaseRecipients`。PUT 接收 `{revision, orgRevision, stage:modification|validation|approval|release, scopes:{departments:[{id,includeSubDepartments}], employees:[{id}], excludedEmployees:[{id}]}}`，一次只修改一个设置，只允许系统管理员修改。每类来源最多100项。兼容旧 `{revision,orgRevision,owners:{modification:[userId],validation:[userId],approval:[userId]}}` 或 `{revision,orgRevision,releaseRecipients:[userId]}`；已有部门或剔除规则时拒绝旧请求覆盖，要求刷新页面。
- 价格草稿和阶段队列的 PATCH 均支持 `remark`（本阶段备注文本，最多2000字，空字符串清空）；只更新备注时可不传 `priceInfo`，仍须提供 `revision`、`productRevision`，队列还需 `stage`。读取返回按阶段分组的 `remarks`，含 `text`、`authorName`、`authorId`、`updatedAt`；客户端不能直接修改该结构或前面阶段的备注。
- `POST /api/product-archive/price-workflow/review/<productId>/` 接收 `{stage,revision,productRevision,action:"include"|"exclude"}`，加入/移出本阶段提交汇总；省略 action 时为 include。要求本阶段操作权限、域权限、全部变动字段编辑权限和两种 revision；加入时检查价格基准，移出不修改价格基准。操作与审计同事务，不发送通知。草稿和阶段读取均返回 `reviewReady`，用来区分保存内容与提交汇总。
- `GET /api/product-archive/price-workflow/queue/?stage=validation|approval` 读取对应阶段已加入提交汇总的产品；传入 `productIds=1,2`（最多100个）读取完整目录当前页的正式值及本阶段修改，无本阶段修改时 `revision` 为空、`pending` 为 false。可加 `source=upstream` 只读取下级提交；不传 `productIds` 时跨可管理域返回全部匹配项，保留 `source` 字段供汇总统计，旧 source 参数仍兼容但页面不再使用。两种读取均按域访问及字段可见权限裁剪。`PATCH /api/product-archive/price-workflow/queue/<productId>/` 保存 `{stage, revision, productRevision, priceInfo, confirmSourceChange?}`，首次直接编辑使用空 `revision`，仍校验阶段负责人、产品域及全部变动字段权限。
- `POST /api/product-archive/price-workflow/advance/` 提交 `{items:[{productId, revision, productRevision}]}`，将完整校验队列提交审核。
- `GET /api/product-archive/price-releases/pending/` 兼容读取审核阶段；`POST /api/product-archive/price-releases/` 提交 `{items:[{productId, revision, productRevision, priceInfo:{}}]}` 确认发版，只接受审核阶段的完整集合。返回 `releases`（按域版本数组）、兼容首个 `release`、实际变动产品数 `publishedCount`；全部恢复原值时只清队列，`release` 为 `null`。
- `GET /api/product-archive/price-releases/?productDomain=...&page=1` 查询历史；`GET /api/product-archive/price-releases/<id>/` 查询版本快照。

旧单产品 POST `submit`、`withdraw`、`publish` 拒绝执行并提示统一入口，不能绕过价格校验及审核；保留 `discard` 用于草稿冲突恢复。上线前需执行迁移 `0073_price_modification_workspace`、`0074_price_release`、`0075_price_submission`、`0076_price_workflow`。0076 为旧队列保留提交草稿快照并默认进入价格校验，防止跳过新增阶段。0075 将旧 submitted 草稿迁入独立队列并恢复工作草稿编辑能力。本次需执行 `0080_price_stage_catalog`，将产品唯一约束改为产品与阶段联合唯一约束，保留既有提交内容，允许校验、审核分别保存同一产品的修改。`0081_price_stage_sources` 增加来源和本地编辑标记；既有正式版本提交归为下级来源，保留内容及修订号，对既有非空修改保守开启覆盖保护。

旧版统一前端预览中的“价格修改”曾提供以下交互模拟；当前预览已切换为本轮新流程。旧版使用当前登录账号有权读取的产品和原字段权限。编辑、保存、取消、重置、三个阶段提交、确认发版、负责人配置及历史版本均在当前页面内存执行，不请求价格草稿、提交、阶段队列、负责人写入或版本接口（管理员选人只读现有组织目录），不写生产价格或审计；刷新后草稿、队列、模拟正式价格和历史一起重置。模拟提交包含当前页面已保存的当前域修改（可跨已访问分页），三个阶段主表均读取完整目录，校验和审核可直接保存本阶段修改，提交预览汇总本次预览可管理域的本阶段待处理项，其他阶段的未提交修改不混入；生产草稿不会被载入或发布。页面与版本抽屉简短标注“交互预览”。仅 `MJ_FRONTEND_PREVIEW=1` 启动的 Vite 开发服务启用，正式构建始终使用真实接口，普通开发服务也不自动启用；不存在接口失败后悄悄切换模拟的回退。其他模块及视图的写操作仍遵循原预览契约。

## 生产资料只读字段（桌面）

产品列表和资料维护新增“结构图纸”“电路图纸”“固件程序”“原理图”四个系统字段，详情“生产资料”区块可查看对应默认主干、递归下级分支、全部状态版本、核验记录及可读取附件。主干改名不会改变关联。仅在展开字段时分页读取；失败可重试，刷新会重新读取，切换产品会丢弃旧响应。手机端保留原有产品入口和布局。

桌面产品清单在“选配维护”后提供“生产资料”视图（原“开发版本”），按图片、产品名称、产品型号、二级分类、三级分类、四级分类、金蝶代码、生命周期及结构图纸、电路图纸、固件程序展示；列表隐藏“原理图”列，详情按原字段权限显示“原理图”，原有字段、数据和权限配置保留。沿用产品域、表头筛选、分页和字段权限，点击“查看版本”打开基础资料与生产资料详情。该视图不追加价格、参数或自定义字段列，产品列表的个人隐藏列设置不影响此视图。

2026-11-24 后续调整（待正式发布）：详情恢复“原理图”，列表仍隐藏该列；“生产资料”增加“测试文件”，并在其后新增同级“开发资料”页签及同名附件字段。两处支持多附件选择、下载、移除，每字段最多20个附件，单文件30MB；产品保存后生效，独立遵循字段权限。桌面端已进入统一预览，手机入口保持原状。预览连接的生产后端尚未支持新字段时，显示“待正式发布后启用”并禁用上传；完整上传保存已在隔离环境验证。后续发布须同时交付后端及权限迁移 `0089_product_material_files`，详见 [资料附件预览记录](docs/material-files-preview-20261124.md)。

列表对当前页有权限的产品读取版本可用状态，最多同时读取 4 个产品。主干及递归下级分支均没有未删除版本时，“查看版本”置灰且不可点击；空默认主干不算有内容。读取中保持禁用，失败显示“读取失败，重试”，不当作空内容。翻页、切换视图或权限变化后重新读取并丢弃旧响应。状态接口 `GET /api/product-archive/products/{产品ID}/development-versions/availability/` 经原有字段权限校验，仅返回可见字段的布尔状态；复用开发管理产品版本接口的完整分支计数（版本明细 `pageSize=1`），不需要新增跨应用接口。

字段 key 为 `developmentVersions.structure`、`developmentVersions.circuit`、`developmentVersions.firmware`、`developmentVersions.schematic`。沿用按产品域启用及权限组配置，只支持隐藏／只读，包括系统管理员也不能编辑版本。迁移 `0071` 将字段加入已有产品域配置；系统管理员为只读，普通组初始隐藏，已有其他字段权限保持不变。产品保存不持久化外部版本内容，Excel 导出不包含这些异步字段。

浏览器调用 `GET /api/product-archive/products/{产品ID}/development-versions/{主干类型}/?page=1`；附件使用同一路径下 `{版本ID}/attachments/{附件ID}/preview/` 或 `download/`。每次请求检查登录、产品管理范围和对应字段权限，再使用产品档案自己的内部服务凭据请求开发管理。文件流保留安全头和 `private, no-store`，不向浏览器返回内部地址或密钥。

后端默认地址为 `http://dev-management-backend:8000`，可由 `DEV_MANAGEMENT_INTERNAL_URL` 配置。需同步交付开发管理的主干范围读取接口，见 [开发管理接口契约](../dev-management/docs/product-archive-version-api.md)。源接口不可用时只提示版本区域加载失败，不影响产品基础资料。

隔离验证（内存测试库；浏览器使用 mock API）：

```bash
PYTHONPATH=packages/platform-backend .local/venvs/product-archive/bin/python apps/product-archive/backend/manage.py test product_archive.test_development_versions
# 启动本地 Vite（端口 5643）后，使用已有 Playwright：
PLAYWRIGHT_MODULE=<playwright/index.mjs绝对路径> node --test apps/product-archive/frontend/tests/development-versions.browser.mjs
```

## 产品分类存储

2026-11-17 13:07（北京时间）分类保存超时修复已正式部署，仅更新后端。修复移除保存时对全部产品无关关系的逐个读取，保留权限、并发和审计；见 [分类保存超时修复](docs/category-save-timeout-20261117.md)。

桌面分类管理在新增、改名、删除和排序保存期间禁用重复提交、整页重新加载及页面离开。服务端分类树为唯一来源，不根据产品缓存补分类或按旧名称规则颠倒层级。改名只提交分类树，产品归属由服务端稳定分类 ID 同步；失败保留输入，真实版本冲突重新读取最新分类，业务删除限制显示原始原因。保存响应丢失或冲突恢复失败时，先点击“重新加载分类”核对结果再继续；被他人删除的分类仍显示未保存名称并保护离开。后端显式 `productUpdates` 还需逐条携带产品 `revision`，并在持锁后复核管理员权限；分类与修订号成对读取，未修改节点不改变资料版本。详见 [分类保存冲突修复](docs/category-save-conflicts-2026-11-16.md)。分类前后端修复已于 2026-11-16 独立正式发布；见 [分类独立发布记录](docs/category-release-2026-11-16.md)。

- 分类节点逐条存入 `product_archive_category`，使用稳定主键、稳定 `key`、`parent_id` 和 `sort_order` 表达产品域及域内一级、二级、三级分类；API 的原字段键和数值层级保持兼容。
- 产品通过 `category_node_id` 外键绑定最深一级分类；`product_domain`、`level_two`、`category`、`level_four` 是兼容接口的展示缓存，不再决定关联关系。
- 分类改名、移动或排序不会更换产品外键。保存时如果客户端擅自重建分类编号，后端会拒绝并要求刷新。
- 0096 待发布规则：不再创建默认分类；现有默认分类数据优先迁入同级第一项，没有同级则归上级，下级留空。以后删除分类时，分支内存在产品（含回收站及仅保留历史路径的产品）或介绍资料则拒绝，须先移走关联数据。
- `product_archive_category_tree` 只保留为旧客户端兼容快照，不是分类关系的数据源。

事故分类恢复先预览、确认无未匹配项后再执行：

```bash
python manage.py repair_product_category_bindings --source-database <临时恢复数据库>
python manage.py repair_product_category_bindings --source-database <临时恢复数据库> --apply
```

## 权限接入

后端不读取 Auth 数据库，也不维护本地白名单或本地角色。

- 当前登录身份通过 Auth `/api/internal/auth/introspect` 校验。
- Auth 的 `canUseSystemAdmin=true` 映射为产品档案最高权限。
- 代理状态不继承 Auth 平台管理员权限，但会按目标用户身份正常继承产品档案“系统管理员”等业务权限组。
- 普通权限只支持 Auth 部门和 Auth 人员，不再支持旧系统角色。
- 部门和人员目录通过同一个 `orgRevision` 快照读取；保存含部门或人员范围的权限时必须提交该版本。
- 产品档案内固定保留且只允许存在一个“系统管理员”权限组；后端禁止删除、改名、停用或降低其字段权限。

Auth 必须注册内部服务名 `product-archive-backend`，产品档案容器使用：

```text
SERVICE_NAME=product-archive-backend
AUTH_SERVICE_INTROSPECTION_SECRET=<product-archive-secret>
AUTH_INTROSPECTION_URL=http://auth-backend:8000/api/internal/auth/introspect
AUTH_ORG_INTERNAL_URL=http://auth-backend:8000/api/internal/org
RUN_MIGRATIONS=1
```

`RUN_MIGRATIONS=1` 必须配置在唯一一个负责迁移的后端容器上；未配置时公共入口脚本只启动服务，不会自动建表。

## 分类介绍资料 API

浏览器接口要求有效 Auth 会话，只有产品档案权限管理员可修改：

| 方法 | 路径 | 用途 |
| --- | --- | --- |
| GET | `/api/product-archive/categories/by-key/<分类key>/media/` | 读取模块根或任一级分类自身的 `videos`、兼容视频/文件及 `revision` |
| POST | 同上 | `multipart/form-data`：`kind=video` 或 `file`、`file`、当前 `revision`；上传立即生效 |
| PATCH | 同上 | JSON：`revision`、完整 `videos: [{id, title, body}]`；按数组顺序保存标题和正文，不能增删或改文件地址 |
| DELETE | 同上 | JSON：`kind=video`，或 `kind=file` 加 `id`，以及当前 `revision` |
| GET | `/api/product-archive/categories/<分类ID>/media/video/` | 浏览器播放视频，支持 Range |
| GET/HEAD | `/api/product-archive/categories/<分类ID>/media/videos/<视频ID>/` | 播放指定视频，支持 Range；替换/删除后旧ID不可读取 |
| GET | `/api/product-archive/categories/<分类ID>/media/files/<文件ID>/` | 浏览器查看/下载文件 |

跨 App 后端只调用内网接口，按 [Auth 内部服务规范](../../ai写代码前必读/auth内部接口说明.md) 提交 `X-Internal-Service` 和 `X-Internal-Auth-Secret`，浏览器不得调用这些地址：

| 方法 | 路径 | 用途 |
| --- | --- | --- |
| GET | `/api/internal/product-catalog/categories/?page=1&pageSize=100&level=3` | 分类目录；`level` 可省略，`pageSize` 最多 200 |
| GET | `/api/internal/product-catalog/categories/<分类ID>/` | 单个分类及介绍资料 |
| GET/HEAD | `/api/internal/product-catalog/categories/<分类ID>/media/video/` | 内部服务读取视频，支持 Range |
| GET/HEAD | `/api/internal/product-catalog/categories/<分类ID>/media/files/<文件ID>/` | 内部服务读取文件 |

目录中的 `id` 和 `parentId` 为稳定数据库 ID，`key` 为分类业务编号；分类改名不变更关联。`introductionVideos` 按播放顺序返回每条视频的 `title`、`body` 和稳定 `url`，供商城同步；分类详情还包括文件元信息和对应 `serviceUrl`。旧 `introductionVideo` 与 `introductionFiles` 保持兼容，`url` 供已登录浏览器使用，`serviceUrl` 仅供通过内部服务鉴权的后端读取。无资料时 `introductionVideos=[]`、`introductionVideo=null`、`introductionFiles=[]`。新增视频使用 POST `kind=video`；替换需额外提交 `id`，删除多视频中的一条必须提交 `id`。标题必填且最多200字，正文最多10000字。稳定ID视频的内部读取路径为 `/api/internal/product-catalog/categories/<分类ID>/media/videos/<视频ID>/`。

2026-12-02 待发布的商品目录 `GET /api/internal/product-catalog/products/`（包括竞品简化 profile）新增 `categoryPath` 名称数组，按“产品域、一级、二级、三级”连续返回实际归属，不包含展示占位符。例如仅归属一级分类时为 `["自制设备", "显示设备"]`，只归属模块根时为 `["自制设备"]`。商城优先使用此路径，同步时不再把旧字段 `category_a/category_b` 的“未分类／其他”占位文字创建为真实分类；旧字段及旧调用方筛选契约保留。采购游标接口 `products/sync/` 已有的 `categoryPath[{id,name,level}]` 契约保持不变。

商城的产品详情接口 `GET /api/internal/product-catalog/products/<产品ID>/detail/` 返回 `introductionVideo`（仅文件名、类型和大小；无视频为 `null`）。商城后端使用 `GET/HEAD /api/internal/product-catalog/products/<产品ID>/video/` 代理播放当前产品的视频，支持 `Range`；此路由仅允许 `maijie-mall-backend` 内部服务访问，不返回会过期的签名文件地址。视频被替换或删除后，旧文件不能再通过该路由访问。

经 Auth 验证的 `maijie-mall-backend` 调用产品目录 `GET /api/internal/product-catalog/products/` 时，每个产品额外返回 `a0_price`（当前自动计算的 A0 参考价）和 `bom_price`（BOM 价格）。对应的产品详情 `priceInfo` 额外返回 `a0Auto` 和 `bomPrice`。这些金额使用两位小数字符串；0 返回 `"0.00"`，未设置或无法计算返回 `null`，不以 A1 代替，也不写回产品。仅增加这两个价格，不返回系数、成本说明或 BOM 明细；其他内部调用方、线材目录及竞品简化目录保持原合同。商城负责在自己的浏览器 API 中仅向商城管理员展示这两个字段。

商城补价另使用 `POST /api/internal/product-catalog/prices/lookup/`，请求 `{"kingdeeCodes":["完整金蝶代码"]}`，每批 1–200 个非空文本代码、每码最多 128 字符。仅允许经 Auth 验证的 `maijie-mall-backend`；按完整代码精确查询未删除的正式档案。响应 `schema_version: 1`，`items` 为每个请求代码返回 `kingdee_code` 和 `found`；命中时另含 `product_archive_id`、`archive_updated_at`、`prices: {a1_price, a0_price, bom_price}`。金额为两位小数字符串；未配置/不可计算为 `null`，真实零价为 `"0.00"`，A1 来源为正式 `a1Approved`。响应禁止缓存，旧目录接口合同不变。该接口不读取商城兜底表、不改价格；商城负责档案未命中时的兜底查询及浏览器字段权限。验证：`python manage.py test product_archive.test_internal_prices product_archive.test_internal_catalog`。本接口已随商城兜底取价由 `MJ-20261113-007` 协调正式发布；仅发布本接口，其他工作区预览功能按各自发布记录处理。

## 内部新增产品 API

商城还可通过 `GET/HEAD /api/internal/product-catalog/products/<产品ID>/image-original/?slot=cover` 读取该产品当前关联图片的原始字节。该独立接口仅允许经 Auth 验证的 `maijie-mall-backend` 内部服务访问，`slot` 沿用封面、详情图、其他图片及尺寸图的既有位置名称，单图最多 30 MiB，仅支持已上传或内嵌的栅格图片。失效产品、已移除图片和无效位置不可读取；不接受任意文件路径或远程图片地址。已有图片上传、缩略图、预览图接口和处理逻辑均保持不变。

其他 App 的后端可调用 `POST /api/internal/product-catalog/products/` 新增正式产品。该接口和浏览器新增产品共用产品、分类及参数存储逻辑，但使用独立的内部服务写白名单：

```text
PRODUCT_ARCHIVE_PRODUCT_CREATE_ALLOWED_SERVICES=dev-management-backend,maijie-mall-backend
```

新增调用方时必须把它的正式内部服务名加入该配置；读取目录的白名单不会自动获得新增权限。请求必须携带 `Idempotency-Key`。不含图片时可继续使用原有 JSON 请求；含图片时使用 multipart：

```http
Content-Type: application/json
X-Internal-Service: dev-management-backend
X-Internal-Auth-Secret: <该 App 自己的内部服务密钥>
Idempotency-Key: <本次新增业务的唯一键，最多128字符且不能含空白>
```

```text
Content-Type: multipart/form-data
payload: <下方标准请求格式的 JSON 字符串>
images: <可重复的图片文件字段，按封面、详情图、其他图片的顺序提交>
```

每张图片最大 30 MiB、全部图片合计最大 200 MiB。第一张保存为封面图，之后最多四张保存为详情图，其余保存为其他图片；文件会复制到产品档案自己的受管目录，不引用调用方的临时 URL。相同幂等键重试时，图片文件名、类型、大小和内容必须一致。

标准请求格式：

```json
{
  "schemaVersion": 1,
  "product": {
    "kingdeeCode": "9.1.12.0001",
    "name": "智慧讲台",
    "shortName": "尊享款讲台",
    "model": "MJ-JT-01",
    "brand": "迈杰",
    "unit": "台",
    "productDomain": "自制设备",
    "levelTwo": "讲台",
    "category": "智慧讲台",
    "status": "在售",
    "lifecycle": "成熟产品",
    "productAttribute": "普通产品",
    "configInfo": "标准配置",
    "packageInfo": "木架包装",
    "packageSize": {"length": "120", "width": "70", "height": "90"},
    "productSize": "110*65*85",
    "grossWeight": "65.5",
    "netWeight": "50",
    "hasDebuggingFee": false,
    "debuggingFee": "",
    "hasInstallationFee": true,
    "installationFee": "100.00",
    "optionalProductIds": [123, 456],
    "customFields": {}
  },
  "parameters": {
    "unique": [
      {
        "code": "可省略，省略时由产品档案生成",
        "bid": "投标参数，必填",
        "tender": "招标参数，必填",
        "scheme": "方案参数，选填",
        "tag": "标签，选填",
        "note": "备注，选填"
      }
    ],
    "shared": [
      {"sourceParameterId": "已有共有参数编号"}
    ]
  }
}
```

规则：

- `kingdeeCode`、`name`、`productDomain` 必填；分类路径必须已存在。金蝶代码已存在时返回 `409`，绝不覆盖原产品。
- `optionalProductIds` 可选；提交时会校验产品存在且未删除，并使用正式产品的选配关系表建立一个兼容选配组。任一选配件无效时，产品、参数、图片引用和选配关系均不会入库。
- 产品只接受上例列出的字段。不得提交 `id`、`code`、`SRC-*`、`sourceProductId`、`sourceKingdee` 等旧身份字段。
- `customFields` 只能提交系统设置中已经存在的自定义字段 key。
- 独有参数随产品创建；`bid` 和 `tender` 必填。共有参数只提交 `sourceParameterId`，接口从参数库复制当前内容，不能借此修改共有参数。
- 产品和全部参数在同一数据库事务中保存，任一项失败会全部回滚。每次最多处理 100 个参数。
- 当前版本不处理证书；请求中只要出现 `certificates` 字段就返回 `CERTIFICATES_NOT_SUPPORTED`，避免调用方误以为证书已保存。
- 同一内部服务使用相同 `Idempotency-Key` 和相同请求重试时返回原产品，`idempotent=true`；同一键配不同请求返回 `409 IDEMPOTENCY_CONFLICT`。

首次创建返回 `201`，安全重放返回 `200`：

```json
{
  "ok": true,
  "schemaVersion": 1,
  "source": "product-archive",
  "idempotent": false,
  "product": {
    "id": 123,
    "kingdeeCode": "9.1.12.0001",
    "name": "智慧讲台",
    "revision": "2026-09-23T12:00:00+00:00",
    "parameterOrder": ["PARA-...", "SHARED-001__123"]
  },
  "parameters": {
    "unique": [{"code": "PARA-...", "type": "unique", "sourceParameterId": ""}],
    "shared": [{"code": "SHARED-001__123", "type": "shared", "sourceParameterId": "SHARED-001"}]
  }
}
```

主要错误码为 `IDEMPOTENCY_KEY_REQUIRED`、`UNSUPPORTED_SCHEMA_VERSION`、`INVALID_PRODUCT_FIELD`、`KINGDEE_CODE_CONFLICT`、`PARAMETER_CODE_CONFLICT`、`SHARED_PARAMETER_NOT_FOUND`、`CERTIFICATES_NOT_SUPPORTED` 和 `IDEMPOTENCY_CONFLICT`。失败响应统一包含 `ok=false`、`code` 和 `error`。

## 平台入口

产品档案已接入根 Docker 编排、网关、Auth 内部服务认证和 Portal 模块目录。平台入口为 `/product-archive/`，API 前缀为 `/api/product-archive/`，受保护附件前缀为 `/files/product_archive/`。

产品档案同时向线缆商城提供内网线材目录：`/api/internal/product-catalog/`。该前缀不注册到网关，
只允许通过 Auth 验证后的 `cable-mall-backend` 内部服务凭据访问；目录导出产品域为“配套线材”的销售字段和受保护图片读取地址，并兼容尚未迁移的旧“线材”数据。

商品对象固定返回 `commodityAttribute`、`commodityAttributeTextColor` 和
`commodityAttributeBackgroundColor`。两个颜色值均为六位十六进制字符串，分别用于文字和按钮/标签背景；
浏览器接口、产品列表/详情和内部产品目录使用同一映射，调用方不应自行推算浅色背景。
兼容字段 `commodityAttributeColor` 暂时保留，其值与 `commodityAttributeTextColor` 相同。

## 前端浮层规范

- 产品档案内所有弹窗、抽屉、选择窗口和确认框统一使用 `v-floating-layer="floatingLayerBinding('<唯一ID>')"`。
- 浮层层级由工作区动态分配：后打开的窗口始终在最上面；点击已打开窗口时自动提到最上面；关闭时自动释放层级。
- 禁止给窗口根节点写死 `z-index`，也禁止业务打开/关闭函数手工管理层级。
- 跟随鼠标且不可操作的只读提示气泡不参与窗口层级管理。

## 验证

```bash
cd apps/product-archive/backend
python manage.py test product_archive

cd ../frontend
npm ci
npm run build

# 分类视频浏览器回归：本地临时Vite、全mock API，不连接生产
node tests/category-media.browser.mjs
```

Docker 镜像：

```bash
docker build -f apps/product-archive/backend/Dockerfile -t mj_program/product-archive-backend:local .
docker build -f apps/product-archive/frontend/Dockerfile -t mj_program/product-archive-frontend:local .
```

清理超过 24 小时且未被档案引用的上传文件：

```bash
python manage.py cleanup_product_archive_files --hours 24
```

先查看但不删除可使用 `--dry-run`。

<!-- software-suggestions-rollout -->
## 本软件优化建议（桌面）

2026-12-01 按用户要求移除产品档案的「本软件优化建议」菜单、页面及门户建议跳转接入；旧 `/product-archive/suggestions/` 链接回到产品清单。其他模块保留浏览器前进后退与未保存保护，手机菜单保持原有业务入口。已有建议数据和其他应用的建议模块保留。本轮仅更新统一前端预览，尚未正式部署。

## BOM物料周期与加工时间

桌面物料详情的“扩展资料”新增零件周期（天）与加工时间（小时），均可留空、清空或填写非负小数（最多6位小数）。这两个值独立于计时/计件工时，沿用原BOM管理权限、修订冲突检查与未保存保护。物料创建、详情、列表及产品BOM节点接口同步提供 `partCycleDays`、`processingTimeHours`；标准BOM导入可识别同名可选扩展列，复用已有物料时不覆盖其主档。迁移0082为已有物料保留空值。

前端预览连接旧后端时允许查看、填写；若后端尚不支持这两个字段，保存涉及它们的修改会提示尚未上线并保留草稿，避免误报成功。正式部署后正常保存到物料主档。

迁移 `0084_price_review_selection` 为工作草稿和阶段记录增加 `review_ready`。已有上级来源记录保留在本阶段提交汇总，原自行保存内容与工作草稿保持未选；不丢弃已有价格、备注或来源。

### 采购专用产品同步接口（2026-11-15 已发布）

`GET /api/internal/product-catalog/products/sync/` 仅允许经内部鉴权的 `procurement-management-backend`。支持 `limit=1..500`、固定 `syncUntil` 和签名 `cursor`；游标有效期 24 小时。返回 `ok/items/syncUntil/nextCursor`；每条包含稳定 `id`、内容 `revision`、`updatedAt`、`code/name/shortName/model/brand/unit/status/lifecycle/active/deleted` 及 `categoryPath[{id,name,level}]`。包含删除标记，分类祖先改名或移动也改变产品内容修订。无编码返回空字符串，不生成虚构业务代码。

采购每 300 秒全量轻量对账，失败保留已成功页，不以缺页推断删除；过期窗口重新全量读取。该接口只读取产品身份及分类，不包含成本、价格、图纸或工时。验证：`PYTHONPATH=packages/platform-backend python apps/product-archive/backend/manage.py test product_archive.test_internal_products product_archive.test_internal_materials`。采购侧身份、销售确认和资料接入范围见 [接入矩阵](../procurement-management/docs/product-archive-integration.md)。已于 2026-11-15 与采购后端／前端／worker 配套发布，见 [发布记录](../procurement-management/docs/product-archive-release-2026-11-15.md)。


2026-11-24：自制物料同步候选为 `production-scheduling-backend` 开放官方 `/api/internal/product-catalog/materials/` 服务读取，复用 Auth 校验与完整性游标，不向生产排程返回价格、工时或仓储科目。原采购、仓储契约保留，无数据库迁移；本轮未正式发布，配套安装及验证见[生产排程交付记录](../production-scheduling/docs/process-material-sync-20261124.md)。


## BOM 模块迁出（2026-12-01，尚未正式切换）

BOM 页面、业务规则和历史数据迁入独立的物料管理 App。当前源码新增冻结、核验和接管机制，默认仍由产品档案提供原 BOM；完成迁移并激活后隐藏旧 BOM 导航与设置，原接口转发到新系统，产品主档继续由本 App 维护。详见 [迁移范围与切换操作](../material-management/docs/bom-module-migration-20261201.md)。本轮未修改生产数据；发布遵循当前先预览、确认后部署的约定。


## 2026-12-02 产品域分类与介绍资料（已发布）

各产品域字段默认全部启用，移除字段管理入口；分类显示为一级、二级、三级，取消默认分类并按规则迁移已有数据。介绍资料树默认展开，产品域和每级分类均可维护自己的视频；商城已同步适配。八域权限与既有产品资料保留。正式发布及验证见 [发布记录](docs/module-category-release-20261202.md)。
