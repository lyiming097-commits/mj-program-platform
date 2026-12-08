# 全平台深度检查报告（2026-11-12）

本轮按当前工作树审查了仓库登记的全部 **21 个应用**，其中包含应用模板及已退役的旧售后系统；同时检查共享鉴权、共享前端和平台路由。结果为 **12 项已确认缺陷、5 项缺失或不完整的边界约束**，另列回归测试与验证覆盖问题。两项确定的 P1 问题应优先处理。

**本次没有修改业务代码、生产数据、配置或正式部署。** 新增的是审查报告及商城规则要求的操作台账。下面列的是本轮找到并能够说明证据的问题，不代表已穷尽所有潜在 Bug；每个系统的实际检查范围和未验证部分均列明。

- 时间：2026-11-12 17:28 至 2026-11-12 17:58:37（北京时间）；开始基线 Git `c26832bfe443a09fa789fb69f4f84402bdb68096`。
- 基线：当前磁盘源码；开始时已有大量未提交内容，检查期间其他任务仍有修改和发布。测试结果对应各次执行读取的源码，不是一个冻结的发布候选版本。
- 验证方式：源码调用链、现有回归测试、隔离数据库和容器、定向异常输入、模拟接口的真实浏览器、生产只读健康探测及关键文件哈希比对。
- 隔离：没有挂载生产数据库或附件；测试使用 SQLite 内存库或网络隔离、数据存于 tmpfs 的临时 PostgreSQL；通知和外部业务服务没有被实际调用。
- 等级：P1 为授权/用户数据隔离错误；P2 为数据正确性、数据丢失、异常处理或重要边界缺失。条件性风险另标前提，不当作线上已发生事故。

## 一、已确认缺陷

### D01 · P1 · 生产订单：代理模式按操作者取业务角色和数据范围

- **触发**：实际操作者配置了 `manager`，代理目标只有 `production`；代理请求中目标身份是目标用户，且 `canUseSystemAdmin=False`。
- **实际结果**：`configured_business_roles()` 返回操作者的 `manager`。订单范围同样从 `auth_actor_user_id/auth_actor_name` 取值；有 manager 时返回全部订单。财务可见性、角色动作授权也复用这些角色。
- **影响**：代理身份不能正确收敛到目标用户权限；可能获得目标本不具备的订单可见范围及业务动作，也可能看不到目标本应处理的数据。这里的问题是业务授权；审计记录操作者本身是正确需求。
- **证据**：隔离角色表复现输出 `target configured role: production; resolved roles: ['manager']`。相关线上运行文件与检查文件 SHA-256 一致；没有在生产执行越权请求。
- **位置**：[common.py:67](/usr/local/mj_program_platform/apps/production-order-new/backend/production_order_new_api/api/common.py:67)、[角色查询:107](/usr/local/mj_program_platform/apps/production-order-new/backend/production_order_new_api/api/common.py:107)、[订单范围:175](/usr/local/mj_program_platform/apps/production-order-new/backend/production_order_new_api/api/common.py:175)。
- **应补约束**：角色和业务归属使用有效用户 ID；实际操作者只进入审计。覆盖目标/操作者角色不同、目标无角色、撤权和代理切换。

### D02 · P1 · 线缆商城：仍开放的旧购物车是全局共享数据

- **触发**：两个都有商城使用权的用户调用旧 `/api/cart/`、购物车明细接口。
- **实际结果**：旧 `CartItem` 没有 owner，GET 读全表，按 ID 修改/删除不检查归属。隔离复现中 B 能读取并删除 A 的购物车行，均返回 200。
- **影响**：跨用户读取、覆盖或删除购物车。旧结算函数还会读取全部旧购物车并在下单后全表清空；该分支为源码确认，未在生产下单验证。
- **证据**：`probe-cable.log`；线上视图和模型哈希一致。新 `ProductCartItem` 已有用户隔离，不能因此忽略仍在 manifest 和 URL 中开放的旧接口。
- **位置**：[CartItem:132](/usr/local/mj_program_platform/apps/cable-mall/backend/cable_mall/models.py:132)、[cart:2224](/usr/local/mj_program_platform/apps/cable-mall/backend/cable_mall/views.py:2224)、[cart_item_detail:2247](/usr/local/mj_program_platform/apps/cable-mall/backend/cable_mall/views.py:2247)、[build_order_from_cart:840](/usr/local/mj_program_platform/apps/cable-mall/backend/cable_mall/views.py:840)。
- **应补约束**：旧接口要么正式退役，要么补用户归属、对象级校验和按用户结算；历史无归属数据需单独处理。

### D03 · P2 · 竞品情报：失败的附件修改仍改变采纳状态

- **触发**：对已采纳提交的附件 PATCH 空分类 `{"category":""}`，或在该路径提交错误 JSON。
- **实际结果**：先把已采纳记录重新打开，再校验请求。校验失败返回 422，但普通 return 使事务正常提交。
- **影响**：页面显示“操作失败”，业务记录却已经退回待审核，后续审核/统计状态改变。
- **证据**：独立数据库复现：HTTP 422，附件分类仍为原值，提交状态变成“待审核”。线上对应文件哈希一致。
- **位置**：[attachment_detail:379](/usr/local/mj_program_platform/apps/competitive/backend/competitive_vue_api/submission_views.py:379)。
- **应补约束**：完整校验成功后才改变业务状态；所有错误返回须保证无业务副作用。

### D04 · P2 · 竞品情报：批量附件中途失败漏清理已存文件

- **触发**：提交多个文件，第一个保存成功，第二个因大小等原因失败。
- **实际结果**：使用 `stored_files = [save_upload(...) ...]`，中途异常时整次赋值没有完成；异常处理遍历的仍是空列表。
- **影响**：请求失败后第一个文件失去业务引用，形成孤儿文件，重试可继续积累。
- **证据**：隔离故障注入中保存尝试 2 次、返回 413、清理调用 0 次。文件存储使用模拟对象；没有创建生产文件。
- **位置**：[create_submission:235](/usr/local/mj_program_platform/apps/competitive/backend/competitive_vue_api/submission_views.py:235)。
- **应补约束**：逐个登记已成功写入的文件，并在任何后续失败时清理；清理失败进入可重试记录。

### D05 · P2 · 新版审批：字段值没有完整按表单类型和值域校验

- **触发**：向已发布表单提交 number=`"NaN"`/`"Infinity"`、select=`"NotAnOption"`、date=`"2026-02-31"`、member=`"does-not-exist"`。
- **实际结果**：申请准备函数接受这些值。number 仅尝试 `float()`，没有有限值检查；select、单日期、人员字段没有相应的完整值域校验。
- **影响**：无效数据可进入申请准备和后续流程处理，影响条件分支、显示、统计和导出。若某成员字段同时承担审批路由，后续路由可能另行拒绝；这不能替代该字段的一般有效性校验。
- **证据**：`probe-form.log`，使用实际表单字段类型和模拟发布快照。附件、department、dateRange 已有专项校验，不在本项泛化为“全部字段无校验”。线上 services 文件哈希一致。
- **位置**：[prepare_workflow_application:680](/usr/local/mj_program_platform/apps/form-designer/backend/form_designer_api/services.py:680)、[数字检查:736](/usr/local/mj_program_platform/apps/form-designer/backend/form_designer_api/services.py:736)、[WorkflowRunPayload](/usr/local/mj_program_platform/apps/form-designer/backend/form_designer_api/schemas.py:48)。
- **应补约束**：按字段类型统一验证值的形状、有限数值、实际日期、发布快照中的选项和有效人员；保存和办理时使用一致规则。

### D06 · P2 · 我要帮助：旧编辑页可以覆盖他人刚保存的内容

- **触发**：A、B 打开同一求助；A 改标题保存，B 在旧页面只改详情后保存。
- **实际结果**：前端提交完整表单；后端只比较组织目录版本，虽然加行锁，但不比较求助记录版本。两个请求均 200，A 的新标题恢复成旧标题。
- **影响**：本人多标签页编辑，或求助人与管理员同时编辑，会静默覆盖内容。行锁不能识别旧草稿。
- **证据**：独立数据库、真实 `help_item` PATCH 复现，`A title lost True`。线上视图哈希一致。
- **位置**：[help_item:1593](/usr/local/mj_program_platform/apps/help/backend/help_api/views.py:1593)、[写入:1673](/usr/local/mj_program_platform/apps/help/backend/help_api/views.py:1673)、[前端完整提交:481](/usr/local/mj_program_platform/apps/help/frontend/src/components/help/HelpFormPage.vue:481)。
- **应补约束**：携带记录 revision/updatedAt，在锁内检查，过期返回 409 并保留用户草稿。

### D07 · P2 · 开发管理：普通项目更新缺少旧草稿冲突检测

- **触发**：两个编辑器基于同一项目快照保存不同字段。
- **实际结果**：项目更新加锁后直接把输入字段覆盖；前端存在发送完整 project 的路径。隔离服务复现中 A 的新名称被 B 的旧名称覆盖。
- **影响**：名称、说明和其他随完整对象回传的字段可能回退；模板同步本身的版本/预览保护不能覆盖普通项目编辑。
- **证据**：真实项目模型和保存服务，两次保存均成功；仅审计写入函数被模拟，业务持久化和锁路径真实执行。
- **位置**：[ProjectService.update:1299](/usr/local/mj_program_platform/apps/dev-management/backend/dev_management_api/projects/services.py:1299)、[前端保存:3575](/usr/local/mj_program_platform/apps/dev-management/frontend/src/components/product-development/ProjectsBoard.vue:3575)、[只读 updatedAt:265](/usr/local/mj_program_platform/apps/dev-management/backend/dev_management_api/projects/serializers.py:265)。
- **应补约束**：记录级修订检查；同时减少无意回传的未编辑字段。

### D08 · P2 · 原型管理：原型需求编辑同样会覆盖旧草稿

- **触发**：两个编辑器基于相同原型需求，先改标题，再用旧标题提交新说明。
- **实际结果**：两次 `/software-requirements/software-defects/{id}` PATCH 均 200，新标题丢失。`updatedAt` 为只读输出，没有 expected revision 输入。
- **影响**：多人或多标签页维护需求发生静默覆盖。
- **证据**：独立数据库和真实 API 路由复现。此处是仍启用的原型需求接口，不是已经返回 410 的旧原型管理接口。
- **位置**：[视图:43](/usr/local/mj_program_platform/apps/prototype-management/backend/prototype_management_api/software_requirements/views.py:43)、[保存服务:128](/usr/local/mj_program_platform/apps/prototype-management/backend/prototype_management_api/software_requirements/services.py:128)、[序列化:60](/usr/local/mj_program_platform/apps/prototype-management/backend/prototype_management_api/software_requirements/serializers.py:60)。
- **应补约束**：对更新、批量更新涉及的对象增加修订冲突检查，明确冲突反馈。

### D09 · P2 · 迈杰商城：模板金额/折扣接受非有限数值

- **触发**：模板的教室折扣、拟投标折扣或拟投标金额传 `"NaN"`、`"Infinity"`、`"-Infinity"`。
- **实际结果**：`_optional_number()` 接受并转换成非有限浮点，模板规范化函数继续成功返回。
- **影响**：非法金额越过校验，结果无法按标准 JSON 序列化；后续 JSON 持久化、计算或前端消费可能失败。没有据此断言生产已存在污染记录，也没有把所有负数/超过百分之百的折扣直接认定为违反业务需求。
- **证据**：三个输入都被实际规范化函数接受，`math.isfinite=False`，严格 JSON 序列化拒绝；线上文件哈希一致。
- **位置**：[_optional_number:462](/usr/local/mj_program_platform/apps/maijie-mall/backend/maijie_mall_api/views_templates.py:462)、[使用处:525](/usr/local/mj_program_platform/apps/maijie-mall/backend/maijie_mall_api/views_templates.py:525)。
- **应补约束**：首先拒绝非有限值，再按字段的真实业务规则定义范围和精度。

### D10 · P2 · 线缆商城：错误请求形状/令牌编码抛未处理异常

- **触发**：外部登录请求 JSON 顶层为 `[]`、`1`、`"text"`；或外部令牌为非 ASCII 的 `é.a`。
- **实际结果**：前者在 `.get()` 抛 `AttributeError`；后者在 ASCII 编码抛 `UnicodeEncodeError`，未转成稳定的参数或认证错误。
- **影响**：无效输入走 500 异常路径，不能按 400/401 处理；登录入口可被重复触发异常。
- **证据**：`probe-cable.log` 直接调用实际解析/认证函数复现异常；没有向生产发送异常请求。
- **位置**：[parse_body:80](/usr/local/mj_program_platform/apps/cable-mall/backend/cable_mall/views.py:80)、[external_login:2764](/usr/local/mj_program_platform/apps/cable-mall/backend/cable_mall/views.py:2764)、[decode_external_token:81](/usr/local/mj_program_platform/apps/cable-mall/backend/cable_mall/external_auth.py:81)。
- **应补约束**：统一要求对象型 JSON、字段类型正确；所有令牌格式/编码异常统一返回认证失败。

### D11 · P2 · 我要奖励：浏览器后退绕过未保存保护并丢稿

- **触发**：从列表打开“申请奖励”，填写标题后按浏览器后退，再前进。
- **实际结果**：没有放弃确认，表单关闭，再前进标题为空。桌面 1440px 和手机 390px 均复现，浏览器无脚本错误。
- **原因**：抽屉自己的关闭按钮检查 dirty，但父级 `handlePopState()` 只拦截软件建议页；直接改变 route 使表单关闭/重置。
- **影响**：用户通过浏览器导航丢失尚未提交的奖励材料。内部关闭按钮已有保护，不代表所有离开路径都有保护。
- **证据**：真实当前前端代码、Chromium、全部业务 API 模拟且阻断外部网络；`probe-reward-browser.log` 和两张截图。
- **位置**：[App.handlePopState:183](/usr/local/mj_program_platform/apps/reward/frontend/src/App.vue:183)、[RewardFormDrawer.watch:185](/usr/local/mj_program_platform/apps/reward/frontend/src/components/reward/RewardFormDrawer.vue:185)。
- **应补约束**：父级路由统一读取表单 dirty/busy，覆盖后退、前进、刷新、页面跳转及提交中离开。

### D12 · P2 · 开发管理：关联软件需求时 PostgreSQL 锁查询失败

- **触发**：给开发项目新增关联软件需求，走普通项目 PATCH 或专门的关联软件需求入口。
- **实际结果**：`_set_software_defects()` 使用不限定表的 `select_for_update()`，同时 `select_related("custom_scope_node__tree")`；`custom_scope_node` 可为空，因此 SQL 含外连接。PostgreSQL 拒绝对外连接可空侧执行 FOR UPDATE。
- **影响**：关联操作抛出 `NotSupportedError: FOR UPDATE cannot be applied to the nullable side of an outer join`，事务失败。SQLite 不执行同等行锁，容易在 SQLite 测试中漏掉。
- **证据**：隔离 PostgreSQL 全量回归中多个关联操作在同一行失败；另对单个用例在全新数据库复验。线上 `projects/services.py` 与检查源码哈希一致。未在生产尝试关联。
- **位置**：[_set_software_defects:712](/usr/local/mj_program_platform/apps/dev-management/backend/dev_management_api/projects/services.py:712)、[nullable 关联:70](/usr/local/mj_program_platform/apps/dev-management/backend/dev_management_api/software_defects/models.py:70)。
- **应补约束**：明确需要锁定的实体表和锁顺序，避免锁可空外连接侧；在 PostgreSQL 中覆盖新增、删除和批量软件需求关联。

## 二、缺失或不完整的边界约束

| 编号 | 系统 / 优先级 | 已确认的边界 | 影响、前提和建议 |
| --- | --- | --- | --- |
| B01 | 竞品情报 / P1（有历史无 ID 数据时） | [view_helpers.py:63](/usr/local/mj_program_platform/apps/competitive/backend/competitive_vue_api/view_helpers.py:63) 对没有 `owner_user_id` 的记录用 `auth_actor_name` 判断所有者。隔离判定：代理目标能读操作者旧记录，反而不能按目标名称读目标旧记录；现代有 ID 的记录隔离正常。 | 代理身份串用，名称也不能可靠区分同名人员。未统计生产此类记录数量，不能断言已影响全部用户。应补历史归属映射，并以有效用户不可变 ID 授权。 |
| B02 | 新版审批 / P2 | [views.py:315](/usr/local/mj_program_platform/apps/form-designer/backend/form_designer_api/views.py:315) 仅当请求携带 `X-Workflow-Updated-At` / `X-Form-Updated-At` 才执行冲突比较。 | 正常前端有版本时会发送，但旧客户端、缺失版本的状态或手工请求可以省略，从而失去旧草稿保护。已有记录更新应强制版本；新建和兼容例外要显式区分。此项为源码确认，未进行 PostgreSQL 并发压测。 |
| B03 | 新版审批 / P2 | [start_workflow_run:782](/usr/local/mj_program_platform/apps/form-designer/backend/form_designer_api/services.py:782) 每次申请生成新 ID，没有请求幂等键；相同输入两次调用得到不同 ID，持久化创建调用两次。 | 第一次提交已成功但响应丢失，重试可能产生两份申请。相同内容也可能是用户有意另发申请，所以不能简单按内容去重；应按用户与一次发起动作的幂等键约束。当前复现模拟了持久化调用，不是生产重复申请统计。 |
| B04 | 线缆商城外部账号 / P2 | [external_login:2764](/usr/local/mj_program_platform/apps/cable-mall/backend/cable_mall/views.py:2764) 未见账号/IP 失败计数或节流；[manifest:19](/usr/local/mj_program_platform/apps/cable-mall/app.manifest.yaml:19) 外部接口无 rateLimit，运行中的平台网关也未对该路径配置专用 limit_req。 | 密码尝试和昂贵密码哈希计算缺少应用/平台入口约束。建议按账号+可信来源 IP 限速并统一失败反馈。本轮未完整核实平台外层代理/WAF，不能宣称公网完全没有外围保护；没有执行密码尝试或压测。 |
| B05 | 迈杰商城异常审核 / P2（规模相关） | [views_anomalies.py:51](/usr/local/mj_program_platform/apps/maijie-mall/backend/maijie_mall_api/views_anomalies.py:51) 每页都遍历全部候选方案、计算状态，再在 Python 中筛选和分页；limit≤100 只限制输出数量。 | 单页成本随全部候选记录数增长，输入 pageSize 不能限制计算量。未用生产数据做压力测试，不认定目前已超时。建议持久化可索引筛选状态，或提供明确的候选范围及异步统计边界。 |

## 三、逐系统覆盖与回归结果

数字为测试框架报告的用例数量；“失败”不等于对应数量的独立业务 Bug，子用例也可能分别计为失败。没有在一个系统新增确认缺陷，不代表该系统没有潜在问题。

| 系统 | 本轮重点检查 | 回归结果 / 发现 |
| --- | --- | --- |
| 后台管理与登录 `auth` | 会话、有效身份/代理、权限、目录与通知队列 | 228 项，跳过 1，其余通过；首次强制 eager 导致队列断言失败，修正隔离设置后通过 |
| 门户 `portal` | 路由、应用入口、鉴权和健康 | 11 项通过；未发现新增确定缺陷 |
| CRM `crm` | 业务范围、日志/客户引用、目录和配置版本、跨应用接口 | 892 项：8 failures、16 errors、跳过 4；存在旧契约/目录 fixture 问题，见下节 |
| 产品档案 `product-archive` | 字段/域权限、价格发版和通知、有效身份 | 471 项：10 failures；大部分停在新的发版核对门槛，见下节 |
| 迈杰商城 `maijie-mall` | 模板数值、方案/工作草稿、审核与列表计算 | 707 项：1 failure、跳过 8；D09、B05 |
| 线缆商城 `cable-mall` | 内外部登录、旧/新购物车、下单归属、解析错误 | 23 项通过；D02、D10、B04 |
| 生产订单 `production-order-new` | 角色、代理范围、订单/财务/CRM 调用 | 419 项，跳过 2，其余通过；D01 |
| 迈杰服务 `after-sales-2` | 项目节点/轮次、人员、CRM 可见性、结算业务边界 | 486 项：2 failures、1 error、跳过 7；其中两项与新售前不进结算规则冲突 |
| 旧售后 `after-sales` | 合并退役状态、旧路由和写入边界 | 已退役，旧 API 410 与文档一致；不把历史业务测试当现役验收 |
| 开发管理 `dev-management` | 项目编辑、参与者/范围、附件、模板同步 | PostgreSQL 844 项：8 failures、36 errors；D07、D12；其余失败分组说明见下节及证据附录 |
| 原型管理 `prototype-management` | 当前原型需求编辑、目录/附件、学校系统代理授权、旧源退役 | 185 项：57 failures、4 errors、跳过 12；大量旧源测试仍预期 200；D08 |
| 任务管理 `task-management` | 归属/代理、标签生命周期、删除撤销、工作区查询 | 987 项：3 failures、跳过 10；两项旧标签预期及一项查询数阈值，见下节 |
| 仓库管理 `warehouse-management` | 库存/单据边界、采购反馈、幂等/并发、清理保护 | PostgreSQL 全量执行 480 秒超时，进度为前 453 项通过；余 21 项分批重跑全部通过，含并发检查。保留超时记录，不表述为单次完整通过 |
| 新版审批 `form-designer` | 发布/申请快照、字段校验、目录/附件、版本与重试 | PostgreSQL 128 项全部通过；D05、B02、B03 |
| 报销 `maijie-expense` | 费用/发票、权限与附件校验、失败路径 | 212 项，跳过 3，其余通过；未把明确允许的多附件总量规则报成 Bug |
| 竞品情报 `competitive` | 所有者/代理、附件写入与事务、异常清理 | 72 项全部通过；D03、D04、B01 |
| 招采情报 `procurement-intelligence` | 读取/管理权限、外部来源抓取、公共 URL 校验 | 77 项：1 error、跳过 1；断网环境中的 DNS 解析错误，非已确认业务故障 |
| 我要帮助 `help` | 授权、人员目录、流程状态、编辑冲突、附件 | 27 项通过；D06 |
| 我要奖励 `reward` | 后端审批/执行权限、表单离开保护 | 后端 29 项通过；前端 D11 在两种宽度复现 |
| 软件反馈 `feedback` | 提交/处理、权限与附件、目录和版本 | 188 项，跳过 9，其余通过；未发现新增确定缺陷 |
| 应用模板 `starter-app` | 规范继承、权限/组织契约、基础交互 | 32 项，跳过 1，其余通过 |

### 现有回归测试仍需整理的地方

这些问题影响回归结论可信度，单独列出，不能拿失败数量冒充线上故障数量。

1. **CRM**：目录已由 Auth 提供，测试仍写本地目录；规划区域已独立，旧测试仍写销售组织中的规划字段；初始化分类/配置修订与测试造数冲突，部分 mock 指向已不存在的函数。`test_online_validation_permissions_and_revision` 的跨销售客户禁止断言与 2026-11-11 已发布的全局拜访客户目录规则冲突，不能据此报越权。需要按当前契约重整 fixture 和断言后再判断剩余失败。
2. **产品档案**：9 个失败明确得到“请先核对发版提交内容”；另 1 个预期组织异常未抛出，可能同样在前置条件停止。新核对流程必须进入通知、回滚和权限测试，不能让用例在前置校验提前结束后仍宣称覆盖这些场景。
3. **迈杰商城**：工作草稿返回新增 `roomWordAttachments: {}` 与旧字典相等断言不一致；数量显示 `2.0` 与 `2` 不应单独作为金额/数量错误。该失败未证明草稿内容丢失。
4. **迈杰服务**：两项失败涉及把售前项目作为结算来源，与 README 的“售前不生成可结算来源”相冲突；列表预计结束日期用例未找到售前行，需核对当前 CRM 阶段/可见性 fixture。本轮没有把它直接认定为生产漏项目。
5. **原型管理**：大量旧原型源测试得到明确 `410 PROTOTYPE_SOURCE_CHANGED`，但仍期望 200；另有结构迁移/旧表列错误。应分开当前学校数据源、原型需求、退役旧源和历史迁移测试，才能形成有效的发布门槛。
6. **任务管理**：2 个标签删除断言未适应“最后位置删除后软删非任务标签，撤销时恢复”的新生命周期；撤销恢复路径存在，不能直接报永久数据丢失。另有工作区 SQL 查询数 6 对阈值 ≤5 的回归，需要明确是否接受新增查询，或恢复性能预算。
7. **开发管理**：844 项 PostgreSQL 回归有 8 failures、36 errors。其中 13 个错误/子用例归于同一外连接锁问题 D12；12 个涉及内部附件响应/连接已关闭，10 个涉及迁移后缺列/旧表约束，需要在独立用例中拆开核对。其余包含 Auth 目录缺少模拟、memory broker 与生产 Redis 字符串断言不同、审计字段顺序以及归属转换/版本删除竞争断言。项目参与者完整维护项目、需求负责人非必填均有 README 明确规则，对应旧断言不算越权或漏校验。未解决的测试失败保留在证据清单，不表述为已全部解释或已通过。
8. **环境失败**：Auth eager 设置、审批 PostgreSQL 专用索引、仓库 PostgreSQL 专用清理/锁、宿主缺少 PIL/httpx/xlrd 等，均单独识别。容器/数据库重跑结果优先于不匹配环境的首轮结果。

## 四、公共能力与在线只读检查

- `python3 scripts/appctl.py check --skip-secrets`：21 个 manifest 通过；没有校验 Secret 内容，不把该命令表述为密钥检查通过。
- Python AST：2,724 个 Python 文件语法解析通过。
- `node scripts/check-backdrop-dismiss.cjs`：各应用及共享组件静态规则通过；静态通过不代表全部交互正确，D11 即属于不同离开路径的问题。
- 共享前端：25 项通过，覆盖会话工具、目录搜索、页签导航、富文本、遮罩点击和搜索选择框；其中包含真实浏览器检查。
- 应用业务容器的已有 Docker 健康状态正常；生产 GET 健康探测成功。CRM、产品档案正确内部健康路径为 `/api/health/`，门户为 `/api/health/ready`；先前按应用 ID 拼接的路径返回 401 不是健康故障。旧售后 410 是退役预期。
- 已对生产订单、线缆商城、竞品、帮助、审批、商城、开发管理的 **10 个关键后端文件** 比较 SHA-256，均与运行容器内文件一致。仅这些文件有此确认，不声称全部工作树等同线上镜像。

## 五、检查限制和未完成的验证边界

- 未用真实员工账号逐个页面、逐种岗位执行生产业务全流程；浏览器新增复现使用模拟 API。手机专项实际复现只覆盖奖励问题及共享组件相关场景，不是全部手机页面的验收。
- 未开展生产负载、全量历史数据扫描、故障切换、备份恢复演练，也没有向生产发送越权/破坏性验证请求。
- SQLite 用于多数功能回归与顺序旧草稿复现；它不能替代 PostgreSQL 真并发锁测试。审批、仓库和开发管理另用临时 PostgreSQL 检查，仍不构成所有分支的并发证明。
- 原型管理连接的独立学校/方案服务及钉钉、OCR、招采源站等上游，本轮检查平台侧授权/调用边界，未对上游独立仓库和所有外部行为做穷尽审计。
- 对历史无 owner ID 的竞品记录，没有查询生产数量；B01 的线上影响需要这一前提。没有发现新增问题的系统，仍保留上述覆盖限制。
- 检查期间其他会话继续变更和发布；未撤销它们。报告所列问题是否随后被其他任务修复，需以目标文件和复现再次核对。

## 六、处理顺序建议

1. 优先修复 D01 的有效身份授权和 D02 的旧购物车隔离；同时确认 B01 的历史数据是否存在。
2. 再处理 D03/D04 的失败副作用、D06/D07/D08 的旧草稿覆盖和 D11 的丢稿。
3. 补齐 D05/D09/D10 输入边界、D12 数据库锁查询、B02 版本必填和 B03 幂等；再落实登录节流与规模预算。
4. 按最新业务契约清理过期测试，让权限、事务回滚、失效重试和并发编辑成为有效回归门槛。

本报告只提出问题和建议，没有实施上述修复。

## 验证附录与证据

- 原始检查日志、隔离脚本和截图：`/tmp/mj-platform-audit-20261112/`。该目录是检查证据，不是源码/数据库回滚备份。
- 关键证据汇总：[platform-deep-review-2026-11-12-evidence.md](platform-deep-review-2026-11-12-evidence.md)。
- 商城按其 AGENTS 要求登记的只读检查：[MJ-20261112-011](/usr/local/mj_program_platform/apps/maijie-mall/docs/operation-log/records/MJ-20261112-011.md)。
- PostgreSQL 分段结果、开发管理失败分组与单项复验结果已记入证据汇总；临时测试容器及数据库已清理。
