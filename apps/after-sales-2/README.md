# 迈杰服务（after-sales-2）

迈杰服务是迈杰平台内的业务应用，覆盖售前项目协同、售中实施、售后服务，以及人员、附件、工单反馈、奖励和结算。`after-sales-2` 是应用标识和代码目录名，不代表系统只做售后，也不再以“迈杰服务2”作为正式菜单名称。

本文根据 **2026-11-20 的正式发布版本**整理。阅读当前功能时以本文为入口；`docs/` 中的预览、截图和发布记录保留各自时间点的状态，不能将早期“尚未发布”或旧版界面说明直接当作当前状态。

## 1. 当前版本与访问入口

| 项目 | 当前情况 |
| --- | --- |
| 应用 ID／目录 | `after-sales-2`／`apps/after-sales-2/` |
| 正式名称与门户入口 | 销售管理 → 迈杰服务 → 售前服务 |
| 应用首页 | <https://oa.hzmaijie.com:4433/after-sales-2/> |
| 桌面售前页面 | <https://oa.hzmaijie.com:4433/after-sales-2/presales-platform/> |
| API 前缀 | `/api/after-sales-2/` |
| 统一前端预览 | <https://oa.hzmaijie.com:4433/__preview/start?app=after-sales-2> |
| 最近正式发布 | 2026-11-20 11:35:33（上海时间），售前逻辑统一修正，保留项目等级及陈子耀个人自审例外 |
| 本轮开发状态 | 前后端及成果迁移 `0037` 已正式上线，服务和公网核验通过；业务写入在隔离环境验证 |
| 微信小程序 | 源码与联调能力已保留，尚未正式上线微信 |

2026-11-09 已合并原“迈杰服务（樊）”的业务数据，新版继续使用本目录与 `/after-sales-2/`，没有交换两个应用目录。旧 `/after-sales/` 仅保留迁移引导和旧链接定位；原业务服务已停止，旧 API 写请求返回迁移提示（410），不直接转发旧 ID 的写入。历史 ID 通过迁移映射解析，目标仍需重新鉴权。详见[生产合并记录](docs/service-consolidation-2026-11-09.md)。记录中的项目、任务、附件及工时数量是当时的验收基线，不是实时数据。

本轮新增能力及业务说明见[售前逻辑统一修正文档](docs/logic-unification-2026-11-19.md)，其中含任务权限表、日期与成果口径、可编辑逻辑图及验证记录。上线版本、备份、迁移与验证边界见[售前逻辑正式发布记录](docs/logic-unification-release-2026-11-20.md)。

**预览只替换前端，不等于正式发布，也不提供隔离业务数据。** 预览连接生产 API，正常保存、上传、确认、催办等操作会作用于真实业务。新后端尚未发布的能力显示“未接入”；完整写入验证使用模拟接口或隔离后端，不通过预览放开权限。

## 2. 快速熟悉业务

首次接触建议按以下顺序阅读和查看：

1. 从“售前服务 → 项目管理”选择一个已有项目，查看其 CRM 阶段、当前并行节点、负责人和项目类型。
2. 在“项目流程详情”理解十九节点的前置依赖，查看节点的真实起止时间、轮次成果及办理入口。
3. 在“项目信息”查看基本信息、费用、需求文档和核算；在“版本与留痕”追溯变更。
4. 从项目任务或“任务中心”打开任务，区分执行、工时、成果提交、指定审核人审核与项目节点推进。
5. 在“数据统计 → 数据总览／产值统计”分别查看经营口径、面积绩效和金额确认。
6. 再了解售前结束后的售中交接，以及售后、现场服务团队和结算流程。

### 2.1 全应用模块

| 模块 | 用途 |
| --- | --- |
| 总览 | 授权范围内的项目、本人待办、临近到期及逾期风险 |
| 售前服务 | CRM 项目同步、流程、任务、人员、资料及数据统计 |
| 售中服务 | 实施节点选择、现场指派、交付审核与售前资料查阅 |
| 售后服务 | 现场服务、寄件售后、驻校巡检三类服务 |
| 工单与反馈 | 问题提交、分派、处理、交流及反馈采纳 |
| 结算中心 | 售中／售后收费节点的费用、收款、开票及更正留痕 |
| 服务团队 | 微信现场服务人员的注册资料、审核与能力标签 |
| 服务奖励 | 奖励管理、实物奖品选择及历史快照 |
| 设置／权限 | 应用角色、授权范围、能力标签和奖品目录 |
| 本软件优化建议 | 桌面建议、讨论、附件及任务联动，经反馈应用正式 API 访问 |

### 2.2 售前流程：十九节点与并行依赖

售前流程不是按列表逐项串行推进。前置节点通过后，后续可用节点自动开始，并记录实际开始时间；并行分支在汇合处等待各自前置条件完成。

```mermaid
flowchart LR
    A[前期立项] --> B[前期方案]
    A --> C[预算匹配]
    C --> D[项目申报]
    B --> E[前期结果]
    D --> E
    E --> F[后期立项]
    F --> G[后期方案]
    F --> H[设备方案]
    G --> I[工程预算]
    H --> J[设备预算]
    I --> K[工程成本管控]
    J --> L[设备成本管控]
    K --> M[效果图]
    L --> N[招标方案]
    M --> O[平面设计]
    N --> P[投标准备]
    O --> Q[结项结果]
    P --> Q
    Q --> R[施工图]
    R --> S[售前项目结束]
```

- 立项、结果节点分别按实际规则判断成功、否决、失败、放弃、挂起或中标，不能将任意处理结果视为通过。依赖定义见 [workflow_rules.py](backend/after_sales_2_api/workflow_rules.py)，节点模板见 [services.py](backend/after_sales_2_api/services.py)。
- 节点卡片展示实际开始与结束日期，完整时间按上海时区展示；缺失时间不推算、不生成示例值。
- 交付节点可多轮推进。新增一轮必须填写原因，新轮成果附件从空开始，历史轮次只读；原因附件与成果附件分别保存。
- 节点回退按依赖关系处理，不按表格序号整批重置，保留不受影响的并行分支及业务历史。
- 项目独立任务、任务审核与节点轮次是不同记录。任务完成不代表可以跳过节点前置依赖；面积／金额计分也不直接推进流程。

### 2.3 售前、售中与现场交接

正常结束售前时选择售中实施节点，在同一事务中结束售前并创建关联售中项目。重复提交或售前回退后再次结束时复用关联项目，不重复建项，也不覆盖已有售中进度。

售中包含项目立项、工程施工、家具安装、设备安装、设备调试、开学保障、项目验收和结束标识八节点，部分实施节点可按项目启停。现场执行人来自已审核的微信服务团队，不复制售前的钉钉人员、排期或费用。

售中“售前资料”复用原资料权限及文件。稳定成果项及不可变版本已上线，按成果项取最新有效版本，审核通过／无需审核完成、节点真实提交才生效。历史未分类资料沿用原查看和交接路径，继续可追溯，原因附件不混入成果。售后则按现场服务、寄件售后、驻校巡检的独立规则派单、提交资料及验收。

服务推进与财务结清独立。售中／售后节点仍需有效完工资料，但不要求先结清才能通过；售前不生成当前服务结算来源。结算中心只记录业务收款和开票，不执行银行转账或税务开票。

## 3. 桌面售前页面

主导航为 **项目管理、任务中心、数据统计**，默认进入项目管理。桌面侧栏只保留“售前服务”；旧桌面 `/after-sales-2/presales/` 兼容进入新版并保留定位。原手机 Web 保持原有入口与界面，不套用桌面新布局。

### 3.1 项目管理与详情

- 支持项目名称、人员、项目类型、节点、CRM 阶段、启动日期、任务状态、等级和紧急程度等条件，按完整筛选结果分页、汇总和导出。
- 提供全部项目、项目类型、CRM 阶段、销售负责人、设计负责人五种分组。各组可单独或全部展开／折叠，保留数量及金额；切换分组、查询、返回和前进后退恢复状态。
- 点击项目名称或行内普通区域进入详情；固定首列，宽表在面板内滚动，拖动、选择文字或操作控件不会误跳转。桌面顶部不提供“新建项目”按钮。
- 项目类型固定为设备、家具、工程、图文、集成、其他。历史“设备类项目”兼容为设备，“装修”兼容为工程；不回写源数据。多类型项目按成员匹配及分组，全局项目数和金额去重。
- 六项限制用于下拉选项，历史“布线”等其他真实类型仍按原值展示、分组，不自动归为“其他”，也不动态加入六项选项。
- “项目销售内容”已从桌面列表、摘要和新版桌面 CSV 移除，底层 CRM 字段保留。旧 URL 的销售内容条件仍以可清除说明展示，避免隐形筛选。
- 统一启动日期取 CRM 首次进入“方案渗透”记录；非 CRM 取本地实际启动日期，缺失不使用创建日期。新版桌面显式发送新口径参数，旧客户端保留原日期契约。
- **“启动时间止”当前仍取 CRM `projectTime` 的年月值**，例如“2026年12月”，不是项目实际结束日期，也不补成具体日。

项目详情包含三个页签：

| 页签 | 内容与维护方式 |
| --- | --- |
| 项目流程详情 | 十九节点、当前节点详情、五角色人员卡、项目任务列表／看板 |
| 项目信息 | 基本信息原位编辑、更多资料、只读费用、需求文档和金额核算 |
| 版本与留痕 | 项目及节点操作、版本、实际人员和代理身份，可展开追溯 |

人员卡展示销售、设计、方案、招投标、商务五角色。销售负责人由 CRM 读取，只读展示；具备维护能力时可编辑其余业务岗位，保留历史多人记录及人员版本校验。

基本信息只保留一个面板。点击“编辑资料”后在原位编辑，显式保存或取消，不跳到重复的“项目资料”区。教学楼、教室数量、项目总面积、设计面积、独立空间数量与更多资料分别保存；教室数量不复制为空间数量。金额、类型继续按既有来源只读，面积和数量允许真实零值及清空。

### 3.2 任务中心与任务详情

任务中心默认看板，可切换紧凑列表。主要分栏为未开始、进行中、待审核、已完成、已打回；存在暂停或取消记录时增加对应栏。已打回依据真实审核结果，与进行中互斥；每栏显示完整数量并独立分页，不把当前页数量当作总量。

任务关联真实项目及流程节点，支持发布、附件、工时、成果说明、审核、回复、个人文字草稿、催办及完整导出。任务详情左侧为资料与成果回复，右侧为真实协作动态。

- 负责人和审核人默认不能为同一人；陈子耀（`0557471237729016`）个人任务自审例外已于2026-11-19正式发布，仅该身份可同时担任两者。其他人员继续互斥，应用权限、CRM 范围、指定审核人及版本校验继续生效；自审仍须提交后由指定有效身份办理，并记录例外审计。详见[正式发布记录](docs/task-self-review-release-2026-11-19.md)。
- 开始、提交、完成、通过和打回按实际状态及服务端能力开放，已完成任务不会因界面入口而重新可写。逐项能力区分负责人执行和提交、发布者及系统／服务管理员维护、指定审核人审核；管理员不能代负责人提交或代审核，代理以有效身份办理。提交不可用时显示对应原因。
- 紧急程度统一为一般、紧急、非常紧急；历史任务优先级按兼容规则读取，“低”和原“一般”均显示一般。按上海自然日距任务计划截止日给出建议，必须采用建议或手选后保存，静默刷新不自动改值。
- 个人草稿按任务和有效 `userId` 隔离，管理员也不能读取他人草稿；正式任务附件供有权查看任务的人员访问，不属于私有草稿。
- 成果说明、审核提交和本人草稿清除在同一事务完成；发表回复不改变任务状态或审核快照。
- 任务周期按计划开始日期过滤，全部周期包含未排期任务。视图、筛选、分页和详情定位保存在 URL。

### 3.3 数据统计：两个子页签

| 子页签 | 内容 | 主要口径 |
| --- | --- | --- |
| 数据总览 | 经营指标、图表、近期项目、人员工作量入口 | 独立年份／周期／统计口径，可按项目启动或方案渗透查看 |
| 产值统计 | 项目数量、项目总面积及已填写／缺失数、面积计分、金额确认、个人面积汇总、维护计分、CSV 与打印 | 面积按项目启动日期归期；金额按确认日期归期 |

两个子页签分别保留筛选、分页及滚动位置，沿用 `tab=overview` 和 `tab=output`。部门选择只影响个人面积汇总，不改变项目明细或数据总览。桌面已移除年度月报、排名、旧“统计分析”项目表和两个设计费／设计产值概览指标；旧兼容接口保留不代表仍有页面入口。

### 3.4 面积绩效

**绩效面积＝设计面积 × 难度系数 × 最终设计阶段系数 × 项目结果系数。**

设计面积来自基本信息。难度、阶段和结果使用后端固定规则，系数只读；空间设计岗位系数由管理员逐项目填写。

| 配置 | 固定规则 |
| --- | --- |
| 难度 | 简单／复制项目 1.0；中等／部分难度 1.2；复杂／新品类、文化建设 1.5；难／全新品类且有难度 2.0 |
| 最终设计阶段 | 概念方案 0.2；效果图 0.4；动画视频、视觉设计、工程量清单各 0.6；施工图 0.8；竣工图 1.0 |
| 项目结果 | 停滞、中途终止各 0.5；设计中、提交图纸／清单各 0.6；投标失败 0.7；投标成功 1.0 |

| 岗位 | 岗位计分面积 |
| --- | --- |
| 空间设计 | 绩效面积 × 项目手填系数 |
| 建模 | 绩效面积 × 0.4 |
| 渲染 | 绩效面积 × 0.8 |
| 视频 | 绩效面积 × 0.6 |
| 施工图 | 绩效面积 × 0.7 |
| 强弱电 | 绩效面积 × 0.6 |
| 视觉设计 | 绩效面积 × 0.3 |

各岗位独立区分未配置、参与、不参与。同岗多人分配比例合计须为 100%，同一人可参与多岗；缺少必要数据时显示待完善，明确不参与记 0。服务端使用 Decimal，面积保留四位小数，按最大余数法处理分配尾差，保证人员合计等于岗位计分面积。

配置由应用系统管理员在项目权限内维护，保存即生效并记录前后值，不另设确认／撤销流程。历史人工配置可原样保留，重新选择后采用固定规则，不批量重算历史。

个人汇总按人累计所有可见项目、所有岗位的分配面积，按姓名稳定排序，不展示排名。部门单选包含下级部门，多部门人员按 `userId` 去重；部门占比＝个人面积合计÷所选部门人员合计，显示两位小数，分母为零显示“—”。分母受当前用户项目权限限制，标明当前可见项目范围；目录读取失败不生成占比，未匹配部门人员单独说明。

### 3.5 金额确认

金额确认与面积绩效、流程推进分别保存。管理员维护设计费、毛利、七项归属人并逐项确认，保留确认快照与原因撤销：

| 基数 | 确认项与比例 |
| --- | --- |
| 设计费 | 空间规划与方案确认 30%；效果图与设计方案交付 30%；施工图（含智能化）交付 30%；中标回款或施工配合完成 10% |
| 毛利 | 需求调研 2%；方案制作 2%；招投标配合 6% |

后端金额以元为单位用 Decimal 计算，页面按标注单位展示，不能把万元输入当作元提交。未填写与零值区分，毛利可为负；确认后相关基数及归属人锁定，修改前需有原因撤销。重复确认、幂等请求及版本冲突均由服务端处理，不回写十九节点状态。

### 3.6 项目等级

**重要等级／金额等级分项已于 2026-11-19 15:41:09（上海时间）正式发布，前后端同步生效。** 在“项目信息 → 基本信息 → 编辑资料 → 更多资料”分别选择并保存；原业务编辑器同步支持。

重要等级“常规、特殊、重要”和金额等级“小、中、大”分别手选，可只填一项或分别清空。金额小为不足 50 万元，中为 50 万元至不足 150 万元，大为 150 万元及以上；区间仅供人工参考，不按 CRM 金额自动分档或覆盖。

两项完整时提供九种组合；部分填写显示已填内容与另一项待完善；全空显示未填写。新增 JSON 字段为 `projectImportanceLevel`、`projectAmountLevel`，完整时派生兼容字段 `projectLevel`。不新增数据库迁移，历史六种组合读取时解析，旧客户端兼容、权限、审计和冲突校验均保留。

操作、生产验证、备份与回退见[项目等级正式发布记录](docs/project-level-release-2026-11-19.md)；[开发预览记录](docs/project-level-preview-2026-11-19.md)保留开发时的兼容说明和截图。

## 4. 数据来源、权限与一致性

### 4.1 数据归属

| 数据 | 权威来源／保存位置 |
| --- | --- |
| 登录、有效身份、代理、员工／部门及公司主体 | 平台 Auth 正式接口 |
| CRM 项目名称、客户、负责人、阶段、销售内容、项目金额及 `projectTime` | CRM 授权接口及本应用同步快照 |
| CRM 项目类型 | `integrationWorkTypes`，多值拆分匹配并兼容历史名称 |
| 本地独立项目类型 | `businessData.projectInfo.nature`；缺失不按项目名或任务推算 |
| 面积、教学楼、教室／空间数量、等级、紧急程度、预计招标时间 | 本应用 `businessData.projectInfo`；预计招标时间不复制 CRM 日期 |
| 预计费用／对外报价／实际费用 | CRM `amount`／经 CRM 正式接口读取的商城 `salespersonQuoteTotal`、`a1Total`，不是本地确认产值 |
| 流程、轮次、任务、工时、审批、回复、草稿及审计 | 本应用业务模型与历史快照 |
| 面积绩效／金额确认 | 独立配置及确认模型，分别保存，不相互替代 |
| 私有附件 | 本应用附件记录及持久卷，按目标对象授权下载 |

跨应用只能通过正式 API 集成，禁止直接连接其他应用数据库或导入其内部业务代码。CRM 同步不重置已存在流程，不覆盖本地补充资料、历史附件或软删除状态；一次列表缺失不等于源项目删除。

CRM 项目须满足售前阶段条件及当前有效用户可见范围。桌面新项目查询包含方案渗透、标前准备、挂网投标、待开标评审、中标公示、项目采购、中标待签；原项目列表接口保留方案渗透、标前准备、挂网投标、中标待签四阶段口径。同步准入另包含待审合同、已签合同，历史关联记录继续保留；不同入口不混用阶段范围，也不能靠导入或本地缓存绕过 CRM 授权。

### 4.2 业务角色与终端

| 角色 | 主要能力 |
| --- | --- |
| 业务员 `sales` | 总览、售前／售中／售后、工单反馈及结算；服务团队只读 |
| 服务管理员 `service` | 包含业务员能力，另可管理服务团队认证、节点能力和奖励 |
| 系统管理员 `admin` | 设置、权限、面积计分和金额确认等应用管理能力；任务提交及审核仍须符合负责人／指定审核人身份 |

没有有效管理角色的钉钉人员不能进入业务模块，不能因是项目创建者、负责人、任务执行人或收到转发链接而取得应用权限。Auth 最终系统管理员能力按现有契约映射为应用管理员；本应用管理员不反向授予平台管理员。

授权支持部门、部门及下级、指定人员、排除人员，按现有角色及排除规则计算。代理使用当前有效用户权限，不继承操作者范围；CRM 权限、指定审核人、历史只读及附件对象权限仍需逐项校验。

内部管理使用钉钉 Web；微信现场端使用独立身份，仅访问本人已分派售中／售后工作及本人记录。应用角色或 URL 参数不能将钉钉身份切换为微信现场身份。

### 4.3 更新、版本与审计

- 已有数据后台静默刷新，不清空表格、不重置滚动、折叠、分页或输入；编辑、保存、拖动和选择文字时暂缓应用更新，页面隐藏时暂停轮询。
- 在途请求合并或去重，过期响应不得覆盖新结果；同一有效身份正常续期不整页刷新，换人、代理变化、退出或权限失效仍按身份边界处理。
- 普通节点采用 `expectedUpdatedAt`，项目资料采用 `expectedDraftVersion`；任务、人员、面积配置、核算及结算分别沿用各自版本契约。
- 保存失败或 409 保留输入，不自动覆盖。返回、切换、关闭和浏览器离开均需经过相应未保存／提交中保护。
- 无实际变化的资料保存不制造新留痕。真实写入记录有效用户、实际操作者及时间，历史审核和审计快照不批量改写。

## 5. 技术架构与代码入口

前端采用 Vue 3、Vite、Element Plus、Tailwind CSS 和 ECharts，复用 `packages/platform-ui` 外壳与共享交互。后端为 Python 3.11、Django 5.2 和 Gunicorn；生产使用独立 PostgreSQL、平台 Redis 与私有上传卷。小程序为 uni-app、Vue 3、TypeScript；说明书渲染服务基于 Node.js／Playwright。

| 路径 | 职责 |
| --- | --- |
| `app.manifest.yaml` | App 标识、前后端／数据库／渲染服务、路由、网络、卷与 Secret 挂载 |
| `frontend/src/App.vue` | 平台外壳、会话、应用导航与顶层离开保护 |
| `frontend/src/components/PresalesWorkspace.vue` | 售前主导航、统计子页签、URL 与详情恢复 |
| `frontend/src/components/PresalesProjectQuery.vue` | 项目查询、分组、折叠与表格 |
| `frontend/src/components/PresalesProjectDetailPage.vue` | 桌面项目详情；流程、资料及任务由子组件承接 |
| `frontend/src/components/PresalesTaskWorkspace.vue` | 任务中心；详情见 `PresalesTaskDetailPage.vue` |
| `frontend/src/components/PresalesOverview.vue`、`PresalesOutput.vue` | 数据总览与产值统计 |
| `frontend/src/components/ProjectWorkspace.vue`、`SettlementWorkspace.vue` | 通用项目业务编辑、售中／售后及结算工作区 |
| `frontend/src/serviceApi.js`、`presalesTasksApi.js` | 业务 API 调用、任务契约与字段转换 |
| `backend/after_sales_2_api/urls.py`、`views.py` | 路由及项目等核心业务接口 |
| `backend/after_sales_2_api/models.py`、`migrations/` | 核心业务模型及 Django 迁移 |
| `backend/after_sales_2_api/services.py`、`workflow_rules.py` | 节点模板、推进、回退及依赖规则 |
| `backend/after_sales_2_api/presales_project_query.py`、`presales_overview.py` | 项目完整筛选／汇总及经营统计 |
| `backend/after_sales_2_api/presales_tasks.py`、`presales_collaboration.py` | 独立任务、工时、审核、回复和草稿 |
| `backend/after_sales_2_api/presales_area_performance.py`、`presales_accounting.py` | 面积绩效与金额核算 |
| `backend/after_sales_2_api/settlement_finance.py`、`attachment_views.py` | 结算及逐目标附件授权 |
| `backend/after_sales_2_api/consolidation.py`、`legacy_links.py`、`tools/` | 历史合并、映射及旧链接兼容 |
| `frontend/tests/`、后端 `test_*.py` | 模拟浏览器及后端专项回归 |
| `miniapp/`、`manual-renderer/` | 微信现场端及资料渲染服务 |
| `docs/` | 专项说明、截图、验证和正式发布记录 |

生产服务由 manifest 声明为 `after-sales-2-frontend`、`after-sales-2-backend`、`after-sales-2-postgres`、`after-sales-2-manual-renderer`。后端容器内端口为 8000，渲染服务为 3000，外部统一经平台网关访问，不以开发端口替代正式入口。

## 6. 常用接口

以下路径均相对于 `/api/after-sales-2/`；完整路由以 [urls.py](backend/after_sales_2_api/urls.py) 为准，字段及操作能力以服务端返回声明为准。

| 接口 | 用途 |
| --- | --- |
| `GET session/`、`GET capabilities` | 当前会话、应用权限与业务能力 |
| `GET presales/project-query` | 项目筛选、分组、分页、汇总及导出 |
| `GET/PATCH projects/{id}` | 项目详情／资料维护；资料带 `presalesProjectInfo` 和 `expectedDraftVersion` |
| `POST projects/{id}/nodes/{nodeKey}/rounds/{operation}` | 轮次准备转发／办理，按节点和版本校验 |
| `GET presales/tasks`、`GET presales/tasks/board` | 任务列表及分栏完整数量／分页 |
| `GET presales/tasks/options`、`GET presales/tasks/statistics`、`GET presales/tasks/export`、`GET presales/workload` | 选项、任务统计、导出及人员工作量 |
| `GET/PATCH presales/tasks/{id}`、`POST presales/tasks/{id}/transition` | 任务详情、编辑及状态转换 |
| `POST presales/tasks/{id}/reminder` | 真实催办，开发回归使用模拟接口 |
| `presales/tasks/{id}/work-logs`、`comments`、`draft` | 工时、真实回复及本人草稿，方法和字段见任务接口实现 |
| `GET presales/overview` | 经营概览及相应统计口径 |
| `GET/PATCH presales/projects/{id}/area-performance` | 计分配置，校验配置及设计面积来源版本 |
| `GET presales/area-performance/report` | 面积明细、总面积及已填／缺失数、统一启动日期归期、个人汇总、部门占比及完整 CSV |
| `GET/POST presales/projects/{id}/deliverables` | 成果项、不可变版本、多附件、幂等登记及管理员历史归类 |
| `GET/PATCH presales/projects/{id}/accounting` | 金额核算资料与归属人 |
| `POST presales/projects/{id}/accounting/confirm`、`POST .../accounting/{confirmationId}/revoke` | 金额确认／原因撤销 |
| `GET presales/accounting/report`、`GET presales/accounting/export` | 金额报表与导出 |
| `attachments`、`attachments/{id}/download` | 私有附件上传、查询与授权下载 |
| `settlement-sources`、`settlements/{id}` | 结算来源及记录维护 |
| `GET mobile/v1/home`、`POST mobile/v1/tasks/{assignmentId}` | 微信现场端任务契约 |
| `GET legacy/resolve`、`GET legacy/attachments/{id}/download` | 旧 ID 链接解析及授权附件引导 |
| `GET health/ready`、`GET health/live` | 就绪及存活探测 |

新版桌面 CSV 使用 `exportProfile=presales-desktop-v2`，应用项目类型、启动时间止、删列和三档紧急程度等口径；旧客户端保留原导出契约。`presales/statistics` 和 `presales/reports/monthly` 为保留的兼容接口，不能据此恢复已删除的桌面入口。

## 7. 开发与验证

### 7.1 开始前

从仓库根目录操作，先阅读本目录 [AGENTS.md](AGENTS.md)、平台[开发规范](../../skills/mj-platform-standards/SKILL.md)和[每次运行必读](../../ai写代码前必读/README.md)。常规修改保持在本 App 内；不覆盖其他任务的工作树，也不直接修改 Auth、门户、根 Compose 或网关。

本项目依赖平台共享包、统一认证和跨应用 API，复制单独 `frontend/` 或只启动 Django 并不构成完整平台环境。前端本地调试可使用 `npm --prefix apps/after-sales-2/frontend run dev`，但 Vite 本身没有业务 API 代理，需另行接入受控网关或模拟接口；日常前端查看优先使用统一预览。

后端开发参数见 [settings.py](backend/mj_backend/settings.py)：`DB_ENGINE`、`DB_NAME`、`DB_USER`、`DB_PASSWORD`、`DB_HOST`、`DB_PORT`、`SQLITE_NAME`、`REDIS_URL`、`MEDIA_ROOT`。默认 SQLite 为内存库，只适合测试，不是可持久化业务环境。CRM 参数为 `CRM_PROJECT_SOURCE_URL`、`CRM_PROJECT_SOURCE_TIMEOUT_SECONDS`、`CRM_PROJECT_SOURCE_SYNC_INTERVAL_SECONDS`；生产服务参数及 Secret 挂载由 manifest 和平台环境管理。

前端公开构建参数包括 `VITE_API_BASE_URL`、`VITE_DING_CORP_ID`。不将完整 `server.env.docker`、数据库密码或其他 Secret 复制到前端目录、源码包或文档。

### 7.2 常用专项检查

服务器现有虚拟环境为 `.local/venvs/after-sales-2/`。新开发环境需使用 Python 3.11 建立虚拟环境，安装 `backend/requirements.txt`，前端按锁文件安装依赖；浏览器测试另需 Playwright 与 Chromium。

以下命令用于代码检查与隔离测试，不连接生产数据库：

```bash
# 模型与 Django 检查
DB_ENGINE=sqlite SQLITE_NAME=:memory: REDIS_URL= \
  .local/venvs/after-sales-2/bin/python apps/after-sales-2/backend/manage.py check
DB_ENGINE=sqlite SQLITE_NAME=:memory: REDIS_URL= \
  .local/venvs/after-sales-2/bin/python apps/after-sales-2/backend/manage.py makemigrations --check --dry-run

# 按改动选择相关后端专项；此处为项目等级、查询、任务及面积计分
DB_ENGINE=sqlite SQLITE_NAME=:memory: REDIS_URL= \
  .local/venvs/after-sales-2/bin/python apps/after-sales-2/backend/manage.py test \
  after_sales_2_api.test_project_levels \
  after_sales_2_api.test_presales_project_query \
  after_sales_2_api.test_independent_presales_tasks \
  after_sales_2_api.test_area_performance

# 使用模拟 API 的桌面专项
node --test apps/after-sales-2/frontend/tests/projectManagement.browser.test.mjs
node --test apps/after-sales-2/frontend/tests/taskCenterBoard.browser.test.mjs
node --test apps/after-sales-2/frontend/tests/presalesOutput.browser.test.mjs
node --test apps/after-sales-2/frontend/tests/quietSessionRenewal.browser.test.mjs

# 微信现场端类型检查；正式发布另走微信流程
npm --prefix apps/after-sales-2/miniapp run type-check
```

SQLite 不具有 PostgreSQL 相同的行锁和并发语义。涉及迁移、事务、重复提交或冲突的改动，还须在独立 PostgreSQL 数据库验证；不使用生产库作为测试库，不执行真实催办。修改模型须生成并交付迁移，不能用同步建表绕过正常迁移历史。

桌面布局检查覆盖 1920、1440、1024 宽度及 80%、100%、125% 缩放，并回归 390px 原手机入口。界面测试应覆盖长名称、宽表、键盘、URL 返回、权限、失败重试、409 输入保留及离开保护，不能用构建成功代替交互验证。

## 8. 预览、构建、发布与备份

### 8.1 日常交付顺序

1. 核实新盘挂载并备份本轮修改前源码。
2. 完成实现和相关隔离回归，提供截图、验证记录及统一前端预览。
3. 用户确认预览后再正式发布；后续新一轮开发不继承此前“发布”指令自动上线。
4. 发布前完成数据库、附件、旧镜像及源码备份；执行配置预检、候选检查、健康检查和上线核验，记录批次与回退方法。

### 8.2 统一构建与配置检查

生产前端必须显式指定 `server.env.docker`，从平台根目录使用统一构建入口。隔离源码根目录应包含本 App、所需共享 packages／scripts 与依赖，候选输出写入新盘对应的发布批次目录：

```bash
python3 scripts/frontend-release.py check \
  --app after-sales-2 --env-file server.env.docker

# 将示例路径替换为已审定的本批次隔离源码及候选目录
python3 scripts/frontend-release.py build \
  --app after-sales-2 \
  --env-file server.env.docker \
  --source-root /绝对路径/本批次隔离源码根目录 \
  --out-dir /绝对路径/新盘本批次候选产物目录
```

`build` 只构建和检查，不发布。不得直接将裸 `npm run build` 产物替换生产，也不能通过写死企业 ID、删检查或给测试 URL 补参数绕过配置问题。标准正式发布入口为 `bash scripts/app-deploy.sh after-sales-2 server.env.docker`，仅在本批次已获发布授权、备份和候选验收完成后执行；自定义发布也必须执行同一配置检查，并保留无关应用与共享包的在途修改。

详细规范见[生产前端构建防漏配置](../../docs/operations/frontend-release-config.md)。健康检查通过后仍需核对公网实际资源版本、登录、权限、附件和关键业务读取。

### 8.3 备份与恢复边界

所有新建数据库、附件、镜像和源码回滚备份统一放到平台 `backups/` 下。本 App 使用 `backups/apps/after-sales-2/`，其实际存储应为 `/data/disk1/backups/mj_program_platform` 对应的新盘。

```bash
# 写入任何备份前先核对，不能只检查目录是否存在
findmnt -T backups -o SOURCE,FSTYPE,UUID
```

必须确认底层设备为 **`/dev/sda` 对应 XFS，UUID `b6a8a116-d267-4755-b300-758729d7750b`**；未正确挂载时停止备份并恢复挂载，不回退写入系统盘，不新建散落在 `.runtime`、`.local` 或 `/tmp` 的回滚备份。数据库 dump 不包含附件，必须单独备份上传卷，并核对文件、大小及哈希；源码和镜像也不替代数据备份。

代码回滚不自动逆转数据库迁移。生产重新开放且产生新业务写入后，不得直接回灌旧备份，须先冻结并保存新增数据，再制定恢复方案。旧系统归档与迁移映射继续保留，不因更新本 App 删除。

运维说明见[服务器备份存储](../../docs/operations/backup-storage.md)和[部署手册](DEPLOYMENT.md)。部署手册中首次上线、早期备份示例及 Auth／微信前置步骤属于其历史场景；当前备份路径、构建环境和发布流程以本节及平台最新规范为准，不因普通前端更新重新部署 Auth。

需要交付源码包时，先取得平台所有者指定的真实基线 tag 或 commit，再运行 `python3 scripts/package_app.py after-sales-2 --base <指定基线>`；不使用占位基线，不打包 Secret、数据库、上传文件、缓存或构建目录。

## 9. 已知边界与待办

- **项目等级为人工选择**：已正式上线，可单项填写和独立清空；CRM 金额变化不会自动分档，历史记录不批量回填。
- **个人自审仅限明确授权身份**：陈子耀个人例外已发布，不代表其他管理员或同名人员自动获得自审权限，也不额外授予应用使用权或CRM项目范围。
- **微信小程序尚未正式上线**：代码存在不等于微信审核发布完成；后续需核对 AppID、认证、备案、合法域名、隐私配置和真机验收。详见[小程序说明](miniapp/README.md)。
- **固定成果项已上线，历史文件不自动归类**：十类成果按稳定成果项取最新有效版本；上传者明确新增或更新，不能按文件名自动归并。历史附件保留“未分类”及原查看路径，管理员可追加归类，缺少真实提交依据的文件不自动生效。历史交接文档中的“尚未实施”属于旧状态。
- 权威数据缺失显示“未填写”“未记录”或“待完善”，后端缺能力显示“未接入”；不从示例、项目名、等级或任务人员推算业务数据，不把缺失值当作 0。
- 参考 HTML、逻辑图和 PDF 用于对照规则与 UI，不是线上运行入口；截图中的人员、项目及金额不导入正式业务。

## 10. 进一步阅读

| 资料 | 用途 |
| --- | --- |
| [当前工作交接清单（11-20）](docs/工作交接清单-2026-11-20.md) | 未上线／待验收／业务维护事项、任务权限、接手分工及运维资料 |
| [项目详情样式正式发布（11-18）](docs/detail-style-release-2026-11-18.md) | 项目详情与任务页面样式、截图引用、备份及验证证据 |
| [字段与界面统一正式发布（11-18）](docs/ui-unification-release-2026-11-18.md) | 项目类型、三档紧急程度、桌面 CSV 及局部主题 |
| [数据统计子页签正式发布（11-18）](docs/statistics-tabs-release-2026-11-18.md) | 数据总览／产值统计、独立状态及旧链接 |
| [全部更新正式发布（11-18）](docs/all-updates-release-2026-11-18.md) | 静默更新、看板、面积计分及 `0036` 迁移 |
| [售前逻辑正式发布（11-20）](docs/logic-unification-release-2026-11-20.md) | 当前正式版本、成果迁移、任务权限、生产核验、备份及回退 |
| [项目等级正式发布（11-19）](docs/project-level-release-2026-11-19.md) | 本轮保留的等级分项、生产核验、备份与回退 |
| [项目等级开发预览（11-19）](docs/project-level-preview-2026-11-19.md) | 兼容规则、截图和隔离验证；当前状态以正式记录为准 |
| [个人任务自审正式发布（11-19）](docs/task-self-review-release-2026-11-19.md) | 已上线且本轮保留的指定身份例外、生产核验与备份 |
| [个人任务自审开发验证（11-19）](docs/task-self-review-preview-2026-11-19.md) | 权限边界、候选构建及隔离验证；当前状态以正式记录为准 |
| [面积绩效开发记录](docs/area-performance-preview-2026-11-17.md) | 公式、岗位、接口及验证；上线状态以正式发布记录为准 |
| [售前任务接口](docs/presales-tasks-api-2026-11-03.md) | 独立任务、工时和审核基础契约，后续扩展以源码为准 |
| [生产合并记录](docs/service-consolidation-2026-11-09.md) | 迁移映射、旧链接、冻结清点与恢复记录 |
| [项目交接文档](项目交接文档.md) | 历史背景、小程序及固定文件清单待办；旧名称和页面描述已被后续版本取代 |
| [部署手册](DEPLOYMENT.md)／[小程序说明](miniapp/README.md) | 首次部署、现场端联调及微信发布参考 |
| [统一前端预览说明](../../docs/frontend-preview.md) | 预览资格、真实 API、会话与退出方式 |
