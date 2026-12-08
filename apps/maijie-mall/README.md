# 迈杰商城

2026-12-02 分类介绍资料配套已正式发布：商城按产品档案的模块根及各层分类同步各节点自己的视频；桌面介绍视频入口跟随实际选中节点，不沿用父节点视频。手机保留原有入口。一次正式目录同步核验648个产品、213个分类，现有商城产品ID和4个本地商品保留，误停用有效商品0；公网114个静态文件及三尺寸页面复核通过，历史并发诊断不一致的未确定原因和证据完整保留。见 [发布及验收记录 MJ-20261202-004](docs/operation-log/records/MJ-20261202-004.md)。

2026-11-27 后续修正已进入统一预览，未正式发布：补充商城方案路由完成回执的同源直连与窗口消息兼容，修正窗口消息丢失时方案已打开却提示超时；订单入口仅在已保存 CRM 商机关联且当前表单仍为该关联时显示。见 [操作记录 MJ-20261127-003](docs/operation-log/records/MJ-20261127-003.md)。

2026-11-27 12:27:23（北京时间）已配套发布门户商城导航完成回执及异步权限校验取消保护，保持原商城权限；候选与公网真实 dist 各 3 场景通过，商城后端及数据保持。见 [MJ-20261127-002](docs/operation-log/records/MJ-20261127-002.md)。

`maijie-mall` 是平台内独立部署的商品与售前方案 App。前端挂载在 `/maijie-mall/`，API 挂载在 `/api/maijie-mall/`，登录态由平台 Auth Cookie 提供。

项目交接见 [迈杰商城交接说明](docs/项目交接文档.md)，包含业务范围、系统对接，以及教室板书系列定制计价尚待产品档案补充的事项。

操作进度与审计统一见 [进度清单和回滚阶段](docs/operation-log/README.md)。后续每次操作均在该目录登记，记录执行结果、验证证据、备份和恢复边界。

## 功能范围

- 兜底库“含税成本”已映射为 BOM 并于 2026-11-18 正式发布；方案导入和项目“补齐参考价”共用，已填价格和 0 保留，历史空值核对后保存。142 项实际镜像回归及五种物料正式取价通过，[发布与恢复记录](docs/operation-log/records/MJ-20261118-003.md)。

- 型号“定制”跨名称误匹配已于 2026-11-16 13:51:30 正式修复：名称未命中的定制设备按原 Excel 创建临时产品，避免“研讨屏移动支架”误绑“环境升级改造”。仅后端增量，145 项实际镜像回归及正式只读匹配通过；历史草稿未改，发布与恢复见 [008](docs/operation-log/records/MJ-20261116-008.md)。

- Excel 业务员报价覆盖修复已于 2026-11-16 13:14:25 正式发布：方案和公司/个人模板导入优先采用 Excel 报价（包括 0），空白时沿用原默认价；项目教室表兼容“报价单价”表头。历史报价未批量修改，验证及回退见 [006 发布记录](docs/operation-log/records/MJ-20261116-006.md)。

- 方案/模板 Excel 两路匹配已正式发布：名称优先、型号兜底，无唯一候选自动创建临时产品并关联；完整资料指纹避免重复建库，导入失败一起回滚。迁移 0078 与前后端已上线；规则见 [导入匹配](docs/solution-import-matching.md)，验证与恢复见 [发布记录](docs/operation-log/records/MJ-20261116-003.md)。


- 异常说明独立保留（012 已正式发布）：各岗位分别维护，方案修改或审核失效后正文及原作者/时间仍在，已填写人数不归零，无需重新确认；同一方案库后续新版本沿用岗位说明，不同方案库隔离。[正式发布、验证与恢复点](docs/operation-log/records/MJ-20261112-012.md)。

- 阶段筛选快捷操作已正式发布：顶部固定全选/反选，移除阶段搜索及底部取消/完成，勾选立即生效，长列表无需滚到底部确认。仅商城桌面；[发布验证及回滚](docs/operation-log/records/MJ-20261112-009.md)。

- 项目产品统计的阶段列支持带全选/反选的下拉多选，支持清空、URL 恢复，并同步筛选分页、金额及产品来源明细；按产品汇总在“更多筛选”中维护。已正式发布，[上线验证](docs/verification/project-product-stage-filter-release-2026-11-12/README.md)。规则与边界见 [项目产品统计](docs/project-products.md)。

- 桌面“项目产品统计”汇总所有可见项目的原始产品行，支持项目/产品两个视图、缺价筛选、按行编辑保存报价/A1 成本/A0/BOM（按权限），产品汇总展开后也可逐行补录。模板列表及行补录已于 2026-11-11 16:08:04（北京时间）正式发布；接口、口径和验证见 [项目产品统计](docs/project-products.md)。2026-11-12 已增加关联 CRM 项目阶段列，放在序号后，并同步用于产品汇总展开明细；[阶段列上线验证](docs/verification/project-product-stage-release-2026-11-12/README.md)。

- 商城临时产品新增独立文本字段“产品类型（临时）”（API：`product_type`，最多200字），桌面列表、编辑、详情可查看和维护，关键字搜索包含该字段；批量新增模板支持同名列，也兼容“产品类型”和“产品属性”列。此字段不依赖产品档案分类，不触发转正，也不替换原自有/外购属性。加入方案时保存为 `snapshot_json.temp_product_type`，随现有产品明细接口回传 CRM。

- 商城：分层类目、商品检索、商品详情、SKU 属性、收藏夹和方案选品。
- 桌面普通商品在具有产品档案商品编辑权限、且已成功读取该商品时显示可点击的灰色“普通商品”标签，与明星、推荐等标签共用编辑弹窗；改回普通后仍可继续编辑。只读和手机保持原显示。此次调整已由 [MJ-20261120-013](docs/operation-log/records/MJ-20261120-013.md) 正式发布，开发验证见 [012](docs/operation-log/records/MJ-20261120-012.md)；此前隐藏规则的历史发布见 [035](docs/operation-log/records/MJ-20261113-035.md)。
- 教室板书四类商品的桌面规格联动已由 MJ-20261113-018 正式发布。幕布规则后续按最新要求收窄：120寸只显示 1.8m×1.2m，150/180寸只显示 2m×1.2m，隐藏 2m×1m 并纠正旧选值；本次修正已随 [024](docs/operation-log/records/MJ-20261113-024.md) 正式发布，开发验证见 [023](docs/operation-log/records/MJ-20261113-023.md)。其它三类沿用已发布规则，历史验证见 [规格联动验证](docs/verification/board-spec-2026-11-13/README.md)。
- 大屏配套板字段兼容修复已随 [030](docs/operation-log/records/MJ-20261113-030.md) 正式发布：同时识别档案当前“大屏尺寸”和旧“屏幕尺寸”，86寸只显示 2m×1.2m，98寸只显示 2.2m×1.4m；真实档案字段与双入口回归见 [027](docs/operation-log/records/MJ-20261113-027.md)。
- 大屏配套板桌面选配移除110寸按钮，旧110寸选值进入桌面选配时恢复有效屏幕尺寸并重新联动书写板；已随030正式发布，开发验证见 [028](docs/operation-log/records/MJ-20261113-028.md)。
- 单书写板桌面选配中，立柱式-联动升降、立柱式-独立升降、壁挂式隐藏“单板”结构，书写板尺寸只显示92寸；固定单板/微动单板沿用单板结构，切换和旧快照同步纠正。已随030正式发布，开发验证见 [029](docs/operation-log/records/MJ-20261113-029.md)。
- 教室板书系列支持管理员按款式设置卡片封面，卡片仅轮播各款有效封面，代表款优先、无四张上限；详情保留完整图库。默认规则、独立保存接口、隔离回归及预览边界见 [卡片封面](docs/card-covers.md)。
- 商城与方案选品的商品卡片按各款式当前显示档位的最低正价展示，排除 0 和缺失价格；兼容预览仍连接旧版生产 API 的情况。全部款式无有效价格才显示“暂无标价”，具体款式详情继续使用所选款式自身的价格。回归：`node --test apps/maijie-mall/frontend/src/utils/priceDisplay.test.js`、`node apps/maijie-mall/frontend/scripts/commodity-price.browser.mjs`（支持 `PLAYWRIGHT_MODULE`、`CHROMIUM_PATH`、`SCREENSHOT_DIR`）。
- 桌面讲台显示屏卡片按实际产品逐项显示触控规格、完整型号和对应价格，可直接选择具体型号；商城首页与方案选品共用，详情选配补充完整型号。标准版组合屏已补齐商品归属，数据核对、维护命令和预览验收见 [屏幕型号选择](docs/screen-variants.md)。
- 讲台选配：支架复用商品的“屏幕数量”属性，显示屏读取档案隐藏字段 `screen_count`，选配详情以 `screenRole` / `screenCount` 传递。选单／双屏支架仅展示对应显示屏，组合屏属于双屏；切换屏数和恢复旧选配时清除不兼容的显示屏，同时更新金额与方案快照。不选支架时保留完整显示屏列表，不新增配置页。
- 商城类目设置先读取本地分类并显示，再后台同步产品档案，完成后自动更新；同步及保存后的重读不遮挡已有分类，保留当前选择和手动刷新。分类树批量读取，商品数和代表图只查询必要字段，避免逐分类查询和加载完整产品参数。
- 系列介绍：视频弹窗左侧按顺序展示标题和正文，右侧点播及自动播放下一条；移除系列介绍文件入口。通过产品档案多视频接口同步，兼容旧单视频；合同见 [系列介绍视频对接](docs/category-introduction-api.md)。讲台系列没有真实视频时展示三条明确标注的本地演示动画，有真实资料时优先显示真实内容，不写入业务数据库。
- 商品管理：商品资料、价格、媒体与附件、上下架、Excel 导入和商城类目管理。
- 售前业务：客户、商机、阶段、参与人、方案版本、教室配置、成本与毛利、方案复制和导出。
- 项目销售方案及公司／个人模板的教室清单改为通用设备、专用设备、系统集成、家具和环境建设；通用设备下设显示、集控、扩声、录播、网络，专用设备下设班牌、门禁、标考。旧分类自动兼容，保留原产品、报价和手工顺序；Excel 模板、导入导出同步，详见 [教室清单分级](docs/classroom-categories.md)。
- 项目销售桌面方案的教室图纸：名称右侧提供效果图、系统拓扑、强电接线图和弱电接线图，支持多图上传、缩略图及大图预览。普通方案、个人模板按教室保存；公司模板的四类图纸及两类 Word 统一归模板，任意教室或未选教室均可查看。已于 2026-11-12 正式发布，[上线验证与备份](docs/verification/company-template-attachments-release-2026-11-12/README.md)。移除只解除当前对象引用，不删除共用原文件。
- 方案异常审核：销售经理、销售主管、商务、财务四栏全部填写后才确认非异常，支持分岗填写修改、撤销和操作历史，防止并发覆盖。旧说明迁入财务；权限设置可分配四种岗位角色，既有异常审核员保留协作权限。内容变化或新版本后原结论失效。CRM 全阶段卡片显示各栏内容、作者和时间，接口见 [方案异常审核](docs/solution-anomaly-reviews.md)。
- 异常说明现行规则见 012：各岗位独立维护，失效或撤销不清空已填说明/人数，无需再次确认；0074 字段保留兼容旧正文。007 的“历史说明待重新确认”为历史规则，已由 012 替代。[旧发布记录](docs/operation-log/records/MJ-20261112-007.md)。
- 历史订单核对：`python manage.py reconcile_signed_orders mall-plan.json` 默认预览；`--apply` 按核实后的计划生成新方案版本，保留原方案、明细和异常审核历史。审计默认写入持久卷 `/app/images/admin-repairs/`。与 CRM 的执行顺序、备份及验收见 [已签订单核对](../crm/docs/signed-order-reconciliation.md)。
- 数据校正审核承接：用户明确要求沿用原审核的导入，可用 `carry_over_anomaly_reviews` 将原审核承接至当前方案，保留历史、原审核人和时间，原撤销状态不恢复；保护后续人工审核与内容变化，详见 [审核承接](docs/solution-anomaly-reviews.md#数据校正导入的审核承接)。
- 方案 A0/BOM：商城管理员专用单价列、方案内编辑、汇总及 CRM 回传；产品档案读取字段合同见 [A0/BOM 接口说明](docs/solution-admin-prices.md)。
- 方案清单和产品汇总均展示金蝶代码；产品销售、项目销售的完整字段 Excel 导出及“直接录入”模板包含金蝶代码，最小字段导出和“匹配商品”导入模板保持原字段。
- 协作流程：售前任务、消息、提醒、附件、临时产品和产品转正申请。
- 系统管理：Auth 组织目录选人、批量角色分配、权限树和审计日志。
- 方案模板：公司和个人模板按分类管理，支持新建、重命名和删除空分类；悬浮模板行可查看模板名称、适用场景和设备，通过悬浮窗的“编辑简介”打开抽屉编辑并保存。简介保存不改变模板商品、报价或工作草稿，已有模板迁移至各自范围的“未分类”。
- 方案模板 Excel 导出独立校验模板及当前用户的模板草稿，复用普通方案的工作簿格式，不查询同号普通方案、不创建版本；接口、回归和发布边界见 [模板导出](docs/solution-template-exports.md)。
- 桌面方案模板支持拖动名称前的手柄，在模板行前后排序或拖至分类标题转移分类（含空分类和折叠分类），松开后自动保存。筛选下按目标模板的实际位置插入，不覆盖未显示的模板；公司模板沿用管理员维护权限，个人模板只允许本人移动。排序和转移不更改正文、内容更新时间或工作草稿。
- 桌面模板支持叠放合并版本：拖到同业务类型模板行中间，填写合并后的模板名称并确认后合为一行，简介中不同的设备显示为下拉框，切换时整套模板、数量和查看/编辑对象同步切换，合并名称保持不变。原版本名称、报价和草稿分别保留；支持拆出当前版本、整组排序和移类。公司模板仅商城管理员或项目管理员维护，其他用户可只读切换；手机端保持原列表。接口和边界见 [模板合并版本](docs/template-variants.md)。
- 桌面模板简介的名称右侧显示总预算价：项目销售按已保存的预算单价、产品数量和教室间数汇总，产品销售按业务员报价和数量汇总；合并版本切换时同步更新。列表接口返回 `total_budget_price`，不额外加载完整模板，不使用个人工作草稿、目标金额或辅助费用。

## 方案附件

普通方案及公司／个人模板的桌面、手机标题区提供「方案申报书」「建设方案」两个独立入口，各自计数，支持多份 Word 上传（`.doc`／`.docx`，每份不超过 30MB）、PDF 预览、原文件下载及确认移除。旧的未分类方案附件默认归入「方案申报书」。公司模板的附件由全部教室共用；普通方案和个人模板仍是项目销售按当前教室保存、产品销售归整份方案。公司模板套用到普通方案或复制为个人模板时，各教室带入相同引用，之后独立维护。附件及分类随草稿、模板及版本传递。商城镜像内置 LibreOffice 和中文字体，文件只通过对象权限接口读取，无数据库迁移。接口、存储、依赖和隔离回归见 [方案附件](docs/solution-word-attachments.md)。

## 商城产品分类

桌面音频、录播新增按品牌和场景聚合的系列选配入口，如 `itc系列`。每件设备数量1、非必选，可分别取消；商城和方案选品共用。已随 [MJ-20261123-003](docs/operation-log/records/MJ-20261123-003.md) 正式发布，详见[品牌系列选配](docs/brand-series.md)。

桌面商城支持产品域、二级、三级及可选的第四级。点击系列可查看全部商品。有商品且名称有效的子类直接显示名称，空分类和“默认分类”不显示。历史空子类链接自动回到所属系列。已有三级商品可以继续不细分。商城类目设置、方案及选配件选品、临时商品与转正使用同一产品分类路径。统一前端预览仍连接正式商城 API。工作区状态及验证见[四级分类接入记录](docs/operation-log/records/MJ-20261118-007.md)及[四级提议联调](docs/operation-log/records/MJ-20261118-008.md)。

## 产品提议汇总（桌面）

商城选中一级至四级产品分类后，右侧商品列表顶部提供当前分类名称、“我要提议”和该分类独立的未完结数量，弹窗固定当前分类归属及上级路径。各级按层级和完整路径分别提交、统计，父子分类、同名分类与具体商品互不累计。一级至四级入口已于 2026-11-20 正式发布；见 [008 发布与恢复记录](docs/operation-log/records/MJ-20261120-008.md)。数据契约、计数口径和验证见 [分类提议](docs/product-series-proposals.md)。

左侧“产品提议”进入 `/maijie-mall/#/product-proposals`，集中查看商城关联产品的需求，包含在产品开发管理直接创建的相关需求。按需求 ID 去重，按提交时间倒序展示；支持全部／本人、提议内容、产品名称／型号／系列、提交人姓名／ID、状态筛选和每页 25 条分页。筛选和页码保存在 URL，返回汇总页会刷新数据。详情抽屉显示内容、负责人、时间、驳回原因及附件图片；非图片附件沿用现有列表仅展示文件名。

`GET /api/maijie-mall/product-requirements/overview?scope=all|mine` 独立校验 `mall.menu`，只读取商城中未删除且关联有效档案 ID 的产品，经现有开发管理内部接口按每批 150 个产品读取，任何一批失败都会提示重试，不返回部分成功。全部提议不包含已驳回记录；我的提议包含本人已驳回记录。另按商城分类提议来源读取分类记录，并统一去重和过滤；没有具体产品时仍返回分类提议，不扩大为开发管理全库查询。

标签行右侧“新增提议”打开创建抽屉，默认按分类，可搜索产品域、二级、三级以及已有产品的具名子分类完整路径，也可切换为具体产品；共性问题只创建一条分类提议。复用描述、自动名称、预期结果、附件及待审核流程；保存失败保留草稿，附件失败只续传剩余文件。路由、关闭、刷新和宿主导航接入未保存／提交保护，手机菜单保持不变。

`GET /api/maijie-mall/product-requirements/scope-options` 返回产品档案权威目录和商城关联的具体产品。分类创建和名称序号增加 `productScopeLevel: productDomain|categoryA|categoryB`、`productDomain`、`categoryA`、`categoryB`，分类创建的 `sourceId` 固定为 `product-category-proposals`，不带具体产品 ID。后端实时验证分类路径，开发管理使用现有归属字段保存，审核／重提／归属转换沿用现有流程。分类列表、详情和图片按该来源隔离；已有具体产品请求契约保持兼容。商城代理接口独立校验 `mall.menu`，内部仍使用真实用户令牌和商城服务身份。


验证：`python manage.py test maijie_mall_api.test_product_requirement_overview maijie_mall_api.test_product_requirements`、`node apps/maijie-mall/frontend/scripts/product-proposals.browser.mjs`。浏览器测试采用隔离 Vite 与模拟接口，支持 `PLAYWRIGHT_MODULE`、`CHROMIUM_PATH`、`SCREENSHOT_DIR`。

## 平台集成

2026-11-27 统一预览接入门户方案路由回执：门户等待商城公开路由完成后确认打开，异步授权拒绝、守卫中止和取消不再误报成功；已有方案草稿保护保留。门户与商城须配套更新，旧商城无协议时明确提示未确认。协议和验证边界见 [门户商城路由回执](docs/portal-navigation.md)，现场备份与操作记录见 [MJ-20261127-001](docs/operation-log/records/MJ-20261127-001.md)。本次未正式发布。

桌面商城支持点击商品卡片上的属性标签快捷设置商品属性；具有原商品编辑权限时，普通商品也提供可点击的“普通商品”标签（013 已正式发布）。合作设备独立使用主推、次推、备选、待评估四项（033 已发布），其他域保留原五项。沿用产品档案商品权限和原字段，保存不修改下属产品、规格或价格；手机保持原入口。接口及验证见 [商品属性快捷编辑](docs/commodity-attributes.md)，基础功能已由 MJ-20261113-018 正式发布。

2026-11-23 已补齐 35 张成熟独立合作设备卡片的商品关联，刷新商城后，有原商品编辑权限的账号可点击“待评估”设置四种商品属性。既有 112 条商品关联、44 条音频/录播品牌系列成员及产品编号、型号、价格、图片、方案资料保留。数据范围与恢复见 [MJ-20261123-007](docs/operation-log/records/MJ-20261123-007.md)；后续[008](docs/operation-log/records/MJ-20261123-008.md)已发布档案后端的维护/验收命令，商城前后端版本保持不变。新增产品按档案侧[归属验收](../product-archive/docs/cooperative-commodities.md)检查。

2026-11-06 CRM商城读取专项已独立发布：内部 `crm-opportunity-amounts` 摘要增加可选 `projectDetailUrl`，复用金额计算已加载的当前审核方案，按既有方案优先级选择跳转目标；尚无审核方案时返回已匹配项目的方案工作区地址。未匹配项目仍不返回记录，不创建项目或方案，不改变服务认证、金额和异常口径。CRM据此直接打开门户中的商城应用，避免再获取完整产品明细；无迁移，发布记录见 `.codex-artifacts/crm-mall-performance-20261106/release.md`。

商品图片先显示轻量小图，普通详情的当前主图异步升级至最长边 1600 像素；点击放大时先展示已有图片，再异步替换为当前图片的原图，保留原始尺寸和内容。回看已加载的原图直接显示，不再反复退回缩略图。卡片和缩略栏仍使用轻量图片，不预取未查看的原图。商城通过现有内部原图接口读取，并分别缓存详情清晰图和原图。产品档案图片逻辑保持不变，接口及缓存说明见 [商品图片质量](docs/product-image-quality.md)。

- 不保存密码，不签发本地 JWT；后端使用 Auth 注入的 `userId` 映射本 App 的业务用户。
- 只消费平台提供的 `canUseSystemAdmin`，其余角色和业务权限归本 App 管理。
- 组织目录仅由后端通过 Auth 内部接口读取，批量选人提交时校验 `orgRevision`。
- 所有写请求经过平台同源写保护；浏览器 API 请求携带平台 Cookie。
- PostgreSQL schema、上传媒体卷、迁移和审计数据均由 `maijie-mall` 独立拥有。
- 临时产品转正由商城提交并在商城商品审核页审批；审核通过后，商城通过产品档案内部新增接口一次性提交冻结的产品资料、参数、图片和选配件。产品档案创建成功后，商城记录产品档案 ID，正式产品再由目录同步回商城；商城不直接创建本地正式产品或激活临时分类。

主要权限包括 `mall.menu`、`product.menu`、`product.edit`、`product.admin`、`sales.menu`、`task.menu`、`system.menu` 和 `audit.menu`；`solution.direct_import` 仅授予商城管理员和“方案直接录入员”角色，用于在方案 Excel 导入时跳过商品匹配。默认角色与权限由数据迁移初始化。

公司方案模板及分类仅商城管理员（`admin`）和项目管理员（`project_manager`）可新建、编辑和删除，两类管理员都可维护全部公司模板。其他具有方案访问权限的用户可以查看和套用，不能修改公司模板、简介、分类或工作草稿；个人模板及分类仅本人可见和维护。

从已有方案生成模板时，来源列表按用户可见范围批量读取轻量元数据和产品条数，不加载完整产品快照；每个方案优先显示当前生效版本，没有生效版本时显示最新可见保存版本，未保存的 V0 工作区不列出。仅在实际生成模板时读取所选版本的完整内容。

新建公司或个人模板也支持“从方案模板导入”，复用新建方案的搜索选择框，按业务类型显示公司模板和本人的个人模板。导入只复制来源模板已保存的产品、教室配置、报价和辅助费用等内容，生成独立模板，不使用来源的个人工作草稿；目标公司模板仍须商城管理员或项目管理员创建。创建接口接受 `source_template_id`，与 `source_solution_id` 互斥，业务类型以来源模板为准。

商城管理员在本 App 内拥有全部功能和字段权限（含之后新增的权限），前后端按全权限处理；商品管理员（`product_manager`）仍按该角色的专项授权处理。商城角色不会赋予 Auth 平台的系统管理员能力。

A1 独立核价权限已于 2026-11-23 随 [MJ-20261123-003](docs/operation-log/records/MJ-20261123-003.md) 正式发布：新增「A1 核价员」，在「权限设置」中使用部门/人员/排除规则授权，未预先指定核价人员；普通销售的 A1 只读，报价和数量保留原编辑能力。服务端同时约束草稿、版本、模板、Excel、项目产品统计和临时商品的价格写入，商城管理员保持全权限。迁移 `0079`、可信参考价例外及验证边界见 [A1 核价权限](docs/a1-permissions.md)。

直接录入的项目销售 Excel 未填写报价时，推荐出厂价、业务员报价和经销商拟中标价默认采用该行预算单价；产品销售采用报价单价。已有价格（包括 0）和 A1 成本不覆盖。旧数据可用 `python manage.py backfill_direct_import_prices` 预览，再加 `--commit` 修复方案、草稿和模板，并重算 CRM 金额；修复可重复执行，会记录审计日志。

产品销售、项目销售的“直接录入”模板均提供文本格式的“金蝶代码”列。按完整代码经产品档案授权接口获取 A1/A0/BOM，档案没有该代码才查已激活的兜底库；已命中档案但缺某项价格时仍留空。保留 Excel 已填价格（含 0），无代码或两边都未找到时保留原产品行、缺价留空；上游异常则整次导入失败并保留原草稿。名称、型号、参数和报价继续取 Excel，不绑定商城商品。A0/BOM 只对商城管理员显示和手工导入，普通直接录入员的后台自动补价仍保存在方案中。方案和模板导入共用规则，价格来源随快照保存。桌面“项目产品统计”编辑原行后可点“补齐参考价”，核对后明确保存才生效。兜底校验、字段映射、历史差异及发布顺序见 [档案与兜底取价](docs/fallback-pricing.md)。开发验证见 `MJ-20261113-006`；本功能及指定兜底 Excel 已由 `MJ-20261113-007` 正式发布、导入生效，其他选型预览按各自记录处理。

产品销售、项目销售辅助费用采用可增删子表单，选择费用名称（或原位填写其它名称）并手填金额。费用按方案库独立自动保存并公开给项目可见用户，无需保存新版本、无需完成商品匹配；商品清单仍按个人草稿/版本保存。成本、利润、Excel 和 CRM 使用最新公共费用，不分摊到商品行，也不按教室间数重复计算。并发修改会提示冲突，避免旧草稿或旧版本覆盖公共费用；模板费用仍随模板保存。数据兼容与接口见 [辅助费用说明](docs/manual-auxiliary-fees.md)。

## 目录

- `frontend/src/pages/`：商城、商品、商机、方案、任务和系统管理页面。
- `frontend/src/components/`：平台布局、组织选择、类目选择、图片裁剪和审计表格。
- `backend/maijie_mall_api/`：领域模型、API、Auth 组织客户端、序列化和测试。
- `backend/maijie_mall_api/migrations/`：数据库结构与默认权限数据。
- `docs/temp-product-conversion-api.md`：产品档案读取转正申请、下载媒体和回传审核结果的内部接口合同。

## Validate

Run from the repository root:

```bash
python3 scripts/appctl.py secrets ensure --app maijie-mall
python3 scripts/appctl.py check
```

## 后端验证

Create one isolated Python environment for this App from the repository root.

Linux / macOS:

```bash
python3 -m venv .local/venvs/maijie-mall
.local/venvs/maijie-mall/bin/python -m pip install -r apps/maijie-mall/backend/requirements.txt
.local/venvs/maijie-mall/bin/python apps/maijie-mall/backend/manage.py makemigrations
.local/venvs/maijie-mall/bin/python apps/maijie-mall/backend/manage.py makemigrations --check --dry-run
.local/venvs/maijie-mall/bin/python apps/maijie-mall/backend/manage.py check
.local/venvs/maijie-mall/bin/python apps/maijie-mall/backend/manage.py test maijie_mall_api
```

Windows PowerShell:

```powershell
py -3 -m venv .local/venvs/maijie-mall
./.local/venvs/maijie-mall/Scripts/python.exe -m pip install -r apps/maijie-mall/backend/requirements.txt
$AppPython = (Resolve-Path ./.local/venvs/maijie-mall/Scripts/python.exe).Path
& $AppPython apps/maijie-mall/backend/manage.py makemigrations
& $AppPython apps/maijie-mall/backend/manage.py makemigrations --check --dry-run
& $AppPython apps/maijie-mall/backend/manage.py check
& $AppPython apps/maijie-mall/backend/manage.py test maijie_mall_api
```

Commit generated migration files together with every model change. Host-side checks use an in-memory SQLite database and must not be treated as a production migration test. `app-deploy` runs migrations against the App's Docker PostgreSQL database; the handoff packager rejects any file-based local database left in the App source.

## 2026-10-26 体验修复与草稿协议

本轮修复覆盖项目创建授权、商品与购物车业务权限、草稿失败保护与并发冲突、小数数量、搜索时序、购物车写入顺序、加载失败重试和搜索 URL 恢复。定制选配显示“参考价格 · 待核价”，状态贯穿购物车、方案与 Excel；正式计价仍取决于产品档案提供的规则。详细验收见 [修复记录](docs/experience-fixes-2026-10-26.md)。

个人方案及模板草稿 GET 返回不透明 `revision`，写入、清除、导入以及保存正式版本必须传回 `_draft_revision`；导出工作草稿时通过查询参数携带。方案无草稿时仍返回 `null`，其初始 revision 为 `"0"`；模板无草稿时返回 `{payload: null, revision: ...}`。版本冲突返回 `409 WORKING_DRAFT_CONFLICT`，客户端保留本地内容并要求重新读取。清除草稿后不能继续使用旧 revision。失败读取暂停编辑；保存失败阻止导出旧数据，并保护关闭、切路由及刷新。公开辅助费用仍使用其独立的 revision 协议。

```bash
python apps/maijie-mall/backend/manage.py test maijie_mall_api.test_experience_fixes maijie_mall_api.test_working_draft_concurrency
node apps/maijie-mall/frontend/scripts/experience-catalog.browser.mjs
MALL_TEST_PYTHON=/path/to/app-python node apps/maijie-mall/frontend/scripts/experience-drafts.browser.mjs
```

浏览器回归支持 `PLAYWRIGHT_MODULE`、`CHROMIUM_PATH` 和可选空目录 `MALL_TEST_OUTPUT`。草稿脚本自行启动独立 SQLite、合成账号和本地 API 服务，结束后关闭；保留临时证据路径供核对。设置 `MALL_FRONTEND_ORIGIN` 可验证已经构建的前端，业务 API 仍全部转到隔离服务。并发测试需在独立 PostgreSQL 测试数据库执行，SQLite 下会跳过。

## 前端验证

自制遮罩统一使用 `@platform-ui/backdrop-dismiss.js` 的 `v-backdrop-dismiss` 指令。ElementPlus Dialog、Drawer 和 MessageBox 使用库内的按下/松开目标校验，不额外添加 `@click.self` 关闭。保留 `close-on-click-modal="false"` 等既有关闭限制。

运行桌面浏览器遮罩回归（测试自行启动临时 Vite 服务，不连接业务后端）：

```bash
node apps/maijie-mall/frontend/scripts/backdrop-browser-test.mjs
node apps/maijie-mall/frontend/scripts/category-introduction-videos.browser.mjs
node apps/maijie-mall/frontend/scripts/mall-category-loading.browser.mjs
```

需要 Playwright 和 Chromium。共用测试工具安装时，可通过 `PLAYWRIGHT_MODULE` 指向 `playwright/index.mjs`，通过 `CHROMIUM_PATH` 指向浏览器。回归覆盖第三方弹窗、商机工作台抽屉、角色配置选择窗口的跨区域拖动与完整点击。

系列视频回归在浏览器内生成静音测试视频并模拟全部业务接口，覆盖真实连播、点播、末尾停止、异常重试、播放受限、关闭停播、焦点和窗口尺寸；不会连接业务后端或使用真实账号。设置 `KEEP_SCREENSHOTS=1` 可保留临时截图，测试结束打印其路径。

方案价格回归使用隔离 Vite 和模拟接口，覆盖正向/反向毛利联动、详情/汇总编辑、导入行锁定与解锁显示一致、有效零价与缺失价格、草稿保存和重新加载；不会连接业务后端：

```bash
node apps/maijie-mall/frontend/scripts/dealer-margin-link.browser.mjs
```

方案详情的 A1 单价、产品汇总的价格和毛利率在回车或离开输入框时提交，输入过程中不重排或合并产品。详情表按产品行身份绑定输入框，分类标题使用独立标识；汇总仍按原有产品、价格及定制要求合并。避免同名产品改价时输入框被其它行复用，导致跨行误改并保存到工作草稿。

同名产品编辑回归覆盖粘贴、逐字输入、回车、零价、新增行、教室分类、汇总合并、草稿重新加载和手机详情。所有业务请求均为隔离模拟接口，可通过 `MALL_FRONTEND_ORIGIN` 验证发布构建：

```bash
node apps/maijie-mall/frontend/scripts/solution-row-edit.browser.mjs
```

桌面方案及公司／个人模板的产品名称前常驻拖动手柄，直接拖动当前页产品排序，在当前教室内可跨分类移动。工具栏不再提供「排序／完成排序」入口；搜索与分页保持原状态，未显示产品的相对顺序保留。分类标题接受追加，含子分类的大类标题接收到「未分类」。主产品与选配组件整体移动，系统固定费用行不提供拖动入口。也可聚焦手柄，空格选中、上下方向键选择位置、回车放置、Esc 取消。只读及手机不增加排序入口；保存中或草稿冲突时禁用手柄。

手工顺序保存在现有商品快照内，并同步数组与 `sort_order`，继续使用原有草稿和版本冲突保护。旧数据使用自动排序；已排序教室的新产品追加到分类末尾，复制／套用、替换／匹配产品、数量价格编辑、报价预览及 Excel 保留顺序。回归使用全模拟业务接口和独立内存数据库：

```bash
node --test apps/maijie-mall/frontend/src/utils/solutionItemSorting.test.js
node apps/maijie-mall/frontend/scripts/solution-reorder.browser.mjs
python apps/maijie-mall/backend/manage.py test maijie_mall_api.test_solution_item_order
```

桌面方案和公司／个人模板的产品编辑区按抽屉正文可用高度伸缩，扣除工具栏、内边距和分页，表格最低 240px。商品行在表内滚动，外层滚动查看方案信息、教室汇总、辅助费用和清单预览；底部保存／导入／导出栏保持可见，手机沿用原高度上限。视口回归覆盖两种销售业务、多行／少量数据、分页、连续缩放、预览及教室切换，使用模拟接口并输出截图和测量结果：

```bash
node apps/maijie-mall/frontend/scripts/solution-viewport.browser.mjs
```

模板选择与复制回归覆盖新建模板、我的项目和方案详情中的新建方案入口，包括公司/个人模板分组、业务类型筛选、搜索、权限、未保存保护和窄屏：

```bash
node apps/maijie-mall/frontend/scripts/template-categories.browser.mjs
node apps/maijie-mall/frontend/scripts/solution-template-select.browser.mjs
```

商品详情主图和缩略栏使用产品档案缩略图，图片弹窗按需读取档案预览，失败时回退到对应缩略图。图片回归在隔离浏览器中生成 1280px/1600px 测试图片并模拟全部接口，覆盖实际分辨率、预览图不提前加载、不请求原图、切图、旧商品、缺少预览及加载失败，并检查桌面和手机尺寸：

```bash
node apps/maijie-mall/frontend/scripts/product-image-quality.browser.mjs
```

```bash
npm --prefix apps/maijie-mall/frontend ci
npm --prefix apps/maijie-mall/frontend run build
```

## 交付打包

Run from the repository root after validation:

```bash
python3 scripts/package_app.py maijie-mall --base TASK_BASE_TAG_OR_COMMIT
```

Windows PowerShell:

```powershell
py -3 scripts/package_app.py maijie-mall --base TASK_BASE_TAG_OR_COMMIT
```

Replace `TASK_BASE_TAG_OR_COMMIT` with the exact tag or commit assigned by the platform owner. Packaging checks committed, staged, unstaged and untracked changes and rejects anything outside `apps/maijie-mall/`. Send the generated `export/maijie-mall.app.zip`, its printed SHA-256, the assigned platform baseline, and the test results. Do not manually archive local Secret, database, upload, cache or build directories.

## 部署

Linux developers must explicitly deploy with `local.env.docker`:

```bash
bash scripts/app-deploy.sh maijie-mall local.env.docker
```

Windows PowerShell:

```powershell
powershell -ExecutionPolicy Bypass -File ./scripts/app-deploy.ps1 -AppId maijie-mall -EnvFileName local.env.docker
```

macOS with PowerShell 7:

```bash
pwsh -NoProfile -File ./scripts/app-deploy.ps1 -AppId maijie-mall -EnvFileName local.env.docker
```

The Linux shell script depends on Linux Bash, `flock` and `timeout`; do not use it on macOS.

Platform maintainers deploy the accepted package on the target machine with `server.env.docker`. Developers must never receive or use the server environment file, production Secrets or production data.

<!-- software-suggestions-rollout -->
## 本软件优化建议（桌面）

桌面工作台新增「本软件优化建议」，地址为 `/maijie-mall/suggestions/`；共用应用模板的 `PlatformSoftwareSuggestions`。建议按 App ID 隔离，经 `/api/feedback/apps/maijie-mall/suggestions` 正式接口读写，保留本应用原有访问与业务权限；建议服务仍独立校验我要提议的使用权限。原型版本管理沿用原建议和附件记录。

支持状态表格、关注/未读提醒、富文本与图片、视频附件、讨论意见弹窗、编辑、软删除、转为任务及真实任务抽屉；建议不提供分类或阶段字段。宿主导航、浏览器返回和门户提醒深链接入草稿/提交保护。手机菜单保持原有入口；桌面专用系统仍按原终端范围使用。

## 2026-11-11 CRM 读取稳定性（已发布）

内部方案产品接口改为预取时完成排序，并批量读取方案人员及上一版本，避免序列化逐条查库；保持完整返回字段、版本选择和原权限。该查询修复已包含在当日异常审核发布的商城镜像中；配套 CRM 按需加载、并发与日志修复现已正式发布。线上只读验证 1595 个商机、23 个批次无失败，本轮保留商城现有容器。详见 [CRM 与商城读取稳定性修复](../crm/docs/mall-read-reliability-2026-11-11.md)。

## 兜底库管理

桌面侧栏新增“兜底库”，支持查看、搜索、分页、新增、编辑与删除当前兜底物料；“配置维护对象”定位权限设置的“兜底库维护员”，按部门/人员/排除规则授权。另有只读“兜底库查看员”。维护范围、私有价格字段、冲突核对、迁移 0077 和回退边界见 [兜底库管理](docs/fallback-pricing.md)。开发记录 `MJ-20261113-017`；现已由 `MJ-20261113-018` 完成 0077 迁移及前后端正式发布，真实列表和维护接口已接通。此前 007 已发布的取价及 Excel 数据继续运行。

兜底库列表的逐行“编辑”入口已随 [024](docs/operation-log/records/MJ-20261113-024.md) 正式发布：右侧操作列常显，点击直接编辑已有物料；也可通过“金蝶代码 → 详情底部编辑”修改。开发验证见 [021](docs/operation-log/records/MJ-20261113-021.md)。
