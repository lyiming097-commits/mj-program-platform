# 财务报销后端文件导览

按 2026-11-30 当前工作区源码梳理。本文说明文件职责、调用关系和目录建议，不表示工作区内所有修改均已正式发布。

`maijie_expense_api/` 顶层有 **41 个 Python 文件**（包含 `__init__.py`），约 7,529 行。测试已归入 `tests/`，数据库升级放在 `migrations/`；业务文件大多仍平铺。优先值得调整的是职责较集中的 `services.py`（1,521 行）和 `views.py`（1,232 行）。

## 后端外围文件

| 路径，相对 backend/ | 职责 |
| --- | --- |
| `manage.py` | Django 管理命令入口 |
| `requirements.txt` | Python 依赖 |
| `Dockerfile` | 后端镜像、OCR/OFD 依赖和 Gunicorn 启动配置 |
| `mj_backend/settings.py` | 数据库、存储、中间件等项目配置 |
| `mj_backend/urls.py` | 挂载 `/api/maijie-expense/` 和健康检查 |
| `mj_backend/wsgi.py`、`mj_backend/asgi.py` | WSGI/ASGI 服务入口，当前 Docker 启动使用 WSGI |
| `ofd-renderer/pom.xml` | OFD Java 渲染组件的 Maven 构建及依赖 |
| `ofd-renderer/src/main/java/com/maijie/expense/OfdRenderer.java` | OFD 页面渲染和转换组件 |

`__init__.py` 是 Python 包标识。`__pycache__/` 是自动生成的运行缓存，不承担业务职责。

## 业务文件职责

以下路径相对 `backend/maijie_expense_api/`。

### 接口、数据和访问边界

| 文件 | 实际职责 |
| --- | --- |
| `urls.py` | 将 URL 映射到具体接口函数 |
| `views.py` | 单据、审批、付款、附件、OCR、角色及配置等接口；部分接口直接包含事务和业务判断 |
| `services.py` | 单据规范化和保存、金额及抵扣判定、附件验证、数据序列化、流程快照和推进 |
| `models.py` | 单据、明细、附件、审批、已阅、付款、权限、配置等数据库模型 |
| `apps.py` | Django 应用注册 |
| `platform.py` | 统一登录、同源写入及财务报销模块访问中间件 |
| `access.py` | 有效角色、部门范围、单据读取、节点审核和编辑权限 |
| `org_client.py` | 通过 Auth API 读取员工、部门及组织版本，构建部门树 |

### 申报和整单修改

| 文件 | 实际职责 |
| --- | --- |
| `claim_amendments.py` | 审核中的基础信息修改，包括权限、版本校验和审计快照 |
| `claim_requirements.py` | 提交申报、通过审核共用的完整性校验：基本信息、明细、归属、金额、票据及抬头 |
| `application_amounts.py` | 保存申报人填写的核算金额；识别票据是否变化，保留未修改的草稿金额，记录填写来源 |
| `draft_fields.py` | 比较请求和保存快照，判断金额及票据字段是否实际变化，帮助草稿保留原值 |
| `matter_groups.py` | 事项分组数据结构、名称及唯一性检查；页面隐藏分组不等于历史数据已删除 |

新建、草稿保存、提交的主入口仍是 `views.claim_save → services.save_claim`，并不全部在 `claim_amendments.py`。

### 费用明细和金额

| 文件 | 实际职责 |
| --- | --- |
| `item_amendments.py` | 审核明细修改总入口：权限、节点、版本、重试标识检查；分派专用保存路径并记录审计 |
| `item_field_edits.py` | 核算科目、说明、日期、备注、事项等独立字段的定点修改，避免完整规范化重写其他字段 |
| `item_scoped_edits.py` | 金额、抵扣税、承担人、项目、附件和票据补充数据等限定范围修改，以及金额关系检查 |
| `item_deletions.py` | 审核中删除单条费用，检查权限与版本，更新合计和审计 |
| `item_reviews.py` | 逐笔已阅、问题标记、撤销及批量已阅；按节点、轮次和明细版本判断状态 |
| `accounting_departments.py` | 部门归属、部门内承担人、默认承担人、分摊合计和待补全归属的解析及验证 |
| `approval_amounts.py` | 校验并保存核定金额覆盖值，区分原票面金额与核算金额；申报保存也复用它 |
| `accounting_amounts.py` | 共同核算公式：核算不含税金额＝报销金额－有效抵扣税额，保留两位小数 |

三个金额文件的调用关系：

```mermaid
flowchart LR
    A[申报保存 services.save_claim] --> B[application_amounts.py]
    B --> C[approval_amounts.py 核定值校验]
    D[审核完整明细修改 item_amendments.py] --> C
    E[审核单项金额修改] --> F[item_scoped_edits.py 限定字段保存]
    G[services.serialize_item 返回明细] --> H[accounting_amounts.py 核算净额]
```

`approval_amounts.py` 的名称容易让人误以为只服务审核，实际被申报复用。`air_invoice_amounts.py` 则提取航空票面金额，属于识别阶段，不能因名称都有 `amounts` 就直接合并。

### 审批流程

| 文件 | 实际职责 |
| --- | --- |
| `assignment_rules.py` | 部门负责人和指定人员的分配规则，生成报销流程配置 |
| `workflow_returns.py` | 退回目标、前一节点、当前节点操作边界和当前轮次有效记录的计算 |
| `withdrawals.py` | 可撤回目标及撤回执行，处理权限、版本、状态和相关记录 |

审批通过、退回、付款的接口在 `views.approval_decision`。流程快照、下一节点、流程推进、时间线、抄送记录等仍在 `services.py`。只读上述三个文件不能看到完整审批流程。

### 票证识别和税额

| 文件 | 实际职责 |
| --- | --- |
| `invoice_ocr.py` | OCR 总调度：图片/PDF/OFD 分流，读取页面，解析票种、号码、金额、购买方及日期，生成识别结果 |
| `invoice_ocr_engine.py` | RapidOCR 实例与图像识别、文字坐标排序、版面提取及结构化识别辅助 |
| `invoice_ofd_renderer.py` | 调用 OFD 组件生成页面图片或打印 PDF，限制大小、页数、尺寸及执行时间 |
| `invoice_buyer_extraction.py` | 从识别文本提取和清理购买方名称 |
| `invoice_buyer.py` | 校验票面购买方与报销公司抬头是否匹配 |
| `invoice_travel_dates.py` | 提取消费/乘车/出行日期，处理文字及版面位置 |
| `air_invoice_amounts.py` | 提取航空票价、燃油附加、发展基金等票面金额项目及组合 |
| `rail_invoice_tax.py` | 铁路客票税额及证据标准化，保留人工和票面金额优先级 |
| `other_invoice_tax.py` | 航空、公路水路、桥闸通行费及增值税票等其他税额规则 |

购买方“提取”和“合法性校验”是两个阶段。票种税额公式与是否允许抵扣也有区别，总体抵扣判定还在 `services.invoice_deduction_result`。

### 配置、科目和工程项目

| 文件或数据 | 实际职责 |
| --- | --- |
| `defaults.py` | 默认流程、发票抬头、单据类型等初始配置及旧分类定义 |
| `expense_categories.py` | 费用类型目录、历史分类保留、有效分类合并及 OCR 分类推荐 |
| `expense_category_catalog.json` | 随代码提供的费用类型基础目录 |
| `accounting_subjects.py` | 加载默认核算科目、版本和费用类型对应科目 |
| `data/expenseAccountingSubjects.json` | 默认核算科目分组、名称及关联数据 |
| `information_catalogs.py` | 可编辑费用类型和科目目录，稳定 ID、关联、启停、版本控制；生成无下级分类科目的末级选项 |
| `department_settings.py` | 费用部门启停和设置接口，供归属选择及保存校验使用 |
| `project_settings.py` | CRM 项目转工程项目，维护名称、年份、承担人和转换记录，支持删除及工程项目选项接口 |
| `crm_projects.py` | 以当前调用者身份核验 CRM 项目；保存费用时依据本地已转换工程项目核验归属，保留必要历史快照 |

可编辑目录以 `ExpenseConfiguration` 中的配置为依据，JSON 提供默认数据。管理员配置后的内容不能简单通过修改 JSON 覆盖。例如“差旅费－电话费 → 电话费”的末级选项由 `information_catalogs.subject_leaf_categories()` 生成，`category_definitions()`、`accounting_directory()` 为选项和保存提供一致的数据。

### 升级、运维和测试

| 目录 | 实际职责 |
| --- | --- |
| `migrations/` | 当前 28 个数据库迁移，记录表结构及必要数据升级历史；不能当作普通过时代码删除 |
| `management/commands/configure_reimbursement_routing.py` | 预检及按参数应用流程配置，可处理指定在途单和所需角色配置 |
| `management/commands/configure_payment_cosign.py` | 预检及应用付款会签配置，可同步指定在途单 |
| `tests/` | 按访问、单据、明细、发票、设置、流程、迁移分组；公共辅助逻辑在 `tests/support/` |

## 主要调用链

业务请求先经过 `platform.py` 的身份和模块访问检查，再由路由进入接口。接口和业务处理会继续检查单据、部门、节点及有效身份权限。

| 操作 | 主要路径 |
| --- | --- |
| 保存/提交申报 | `urls → views.claim_save → services.save_claim → 单据规范化、身份/项目/归属解析、申报金额处理 → models`；提交还执行 `validate_claim_requirements` 并建立或推进流程 |
| 审核修改明细 | `urls → item_amendments.item_amendment → save_amendment → 按 editField 分派专用保存 → 更新明细、单据版本及审计 → serialize_claim` |
| 通过/退回/付款 | `urls → views.approval_decision → 权限、节点、版本及完整性检查 → workflow_returns / services 流程推进 → 审批及付款记录` |
| 识别票证 | `urls → views.invoice_ocr_recognize → invoice_ocr.recognize_invoice_file → 页面图像 → invoice_ocr_engine → 文本/版面解析 → 分类推荐和识别结果` |
| 修改科目/分类 | `urls → information_catalogs.information_catalog → 目录与关联校验 → save_catalog → ExpenseConfiguration` |
| 转换工程项目 | `urls → project_settings.project_settings → CRM 项目及员工目录校验 → ExpenseConfiguration`；申报和审核读取已转换项目 |

上表表达关键关系，不是所有事务及异常分支的逐行执行顺序。

## 数据主要保存在哪里

模型集中在 `models.py`，没有“一份 Python 文件对应一张表”的要求。

| 模型 | 保存内容 |
| --- | --- |
| `ExpenseClaim` | 整张报销单、申请人、状态、版本及流程快照 |
| `ExpenseItem` | 每笔费用、金额、科目、归属、项目、识别及核算元数据 |
| `ExpenseAttachment` | 票证和证明附件归属、文件信息及存储引用 |
| `ExpenseApprovalAction` | 审批及修改操作、操作者、节点、轮次等审计记录 |
| `ExpenseItemReview` | 明细已阅和问题状态 |
| `ExpenseClaimCcRecord` | 抄送及阅读记录 |
| `ExpenseInvoiceReservation` | 发票占用及重复提交控制 |
| `ExpensePaymentRecord` | 付款信息和付款凭证引用 |
| `ExpenseRoleAssignment`、`ExpenseRoleRule` | 人员角色以及部门、人员、排除等授权规则 |
| `ExpenseConfiguration` | 流程、分类、科目、工程项目、部门设置等配置 |

附件内容由文件存储保存，数据库保存引用和元数据。源码 `data/` 中的默认 JSON，与附件目录、数据库数据目录用途不同。

## 结构问题与目录建议

1. **平铺影响查找。** 同一业务分散在多个名称前缀下，按业务归组更有帮助；不能只以文件多少或行数多少判断是否该删。
2. **两个大文件职责集中。** `views.py` 和 `services.py` 约占顶层 Python 行数的 37%，混合接口、验证、保存、序列化、审批推进和抵扣规则，建议逐步拆分。
3. **存在双向模块依赖。** `services` 调用金额模块，金额模块又导入它的异常和转换函数；明细入口向字段模块分派，字段模块反向导入其审计辅助；部分业务模块从 `views` 导入 `_error`、`_json_body`。函数内导入延后了部分依赖加载，这不等于当前存在运行错误，但会增加迁移难度。
4. **名称与职责有偏差。** `approval_amounts` 已被申报复用；`crm_projects` 同时处理远端 CRM 读取和本地工程项目核验。适合按职责归属、重命名或拆分。
5. **兼容代码须单独核实。** `approvalAmounts`、旧分类、事项分组等仍有历史读取用途。界面隐藏或字段改名，不能单独作为删除后端代码的依据。

建议结构如下，**尚未执行源码迁移**。子包的 `__init__.py` 省略：

```text
maijie_expense_api/
├── apps.py / urls.py / models.py / __init__.py
├── access/          中间件、角色和单据权限
├── claims/          申报保存、基础信息、必填检查、草稿、申报金额和事项
├── items/           明细编辑、承担分配、删除、已阅
├── workflow/        审批接口、流程推进、退回、撤回、人员分配
├── invoices/        OCR、票面解析、税额、附件访问和票证补充
├── catalogs/        费用类型、核算科目、部门及工程项目设置
├── integrations/    Auth 组织 API、CRM 项目 API 客户端
├── shared/          共同异常、转换、核算金额、HTTP 响应和审计辅助
├── data/            默认科目、费用类型 JSON
├── migrations/      数据库升级历史
├── management/      运维命令
└── tests/           现有测试目录
```

关键归属建议：

- `accounting_departments.py` 放 `items/ownership.py`；部门启停仍由 `catalogs/` 管理。
- `application_amounts.py` 放 `claims/amounts.py`；`approval_amounts.py` 和 `accounting_amounts.py` 放共同核算金额模块，保留各自函数职责。
- `org_client.py` 和 `get_crm_project()` 放 `integrations/`；本地工程项目解析留在项目/归属业务模块。
- `views.py` 中的接口分散到对应业务包，`urls.py` 保留路由汇总。
- `services.py` 中的单据保存、流程推进、序列化、抵扣判定分别回到对应业务；共同异常和数值转换移到 `shared/`，减少反向依赖。
- `models.py` 约 331 行，可先保留集中定义，不必同时拆分。

实施顺序建议：先提取共同异常、解析和响应辅助，再迁移边界明确的 OCR、目录配置等模块，最后拆分单据保存和审批主流程。

迁移要同步处理路由、中间件配置、测试 mock 路径、管理命令、JSON/OFD 文件定位，以及历史迁移对被移动函数的引用；保持外部 API 和数据库结构稳定，对比现有测试清单及新增失败。原有测试问题见[测试整理记录](backend-test-organization-20261130.md)。

## 按问题查文件

| 问题 | 优先入口 |
| --- | --- |
| 提交或通过提示缺字段 | `claim_requirements.py`，以及 `services.normalize_claim_payload` |
| 改一个字段影响其他字段 | `item_amendments.py` 分派，随后查看 `item_field_edits.py`、`item_scoped_edits.py`；申报另看 `draft_fields.py` |
| 金额或抵扣税不一致 | 三个金额模块、`item_scoped_edits.py`、`services.serialize_item` |
| 部门、承担人或分摊金额异常 | `accounting_departments.py` |
| 科目或“电话费”等末级选项找不到 | `information_catalogs.py`，再看默认 JSON 和前端查询/筛选 |
| 工程项目或项目承担人不正确 | `project_settings.py`、`crm_projects.resolve_item_projects` |
| 发票文字、抬头、日期或票种错误 | `invoice_ocr.py` 及对应解析模块 |
| 能登录但不能进入、编辑或审核 | `platform.py → access.py → 相应业务接口` |
| 审批、退回、撤回节点异常 | `views.approval_decision`、`services` 流程函数、`workflow_returns.py`、`withdrawals.py` |

本次只新增导览和 README 入口，未搬迁业务代码。验证范围为文件清单、关键调用关系、文档链接及格式，不构成新一轮业务回归或发布验收。
