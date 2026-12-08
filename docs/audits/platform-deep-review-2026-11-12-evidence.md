# 全平台深度检查证据摘要（2026-11-12）

本文件保存脱敏复现输出，避免只依赖临时目录。全部写入验证发生在隔离数据库或模拟存储中；真实浏览器的业务 API 均被拦截模拟。生产只进行了只读检查。

## 定向复现

### D01 生产订单代理角色

来源：`probe-order.log`。

```text
Proxy effective user: target-user target configured role: production resolved roles: ['manager']
Order scope uses identity: {'actor_id': 'actor-admin', 'actor_name': 'Operator'}
```

### D02 / D10 线缆购物车及非法输入

来源：`probe-cable.log`。

```text
User B list status: 200 contains user A package: True
User B delete status: 200 user A row removed: True
invalid JSON object [] uncaught AttributeError
invalid JSON object 1 uncaught AttributeError
invalid JSON object "text" uncaught AttributeError
Non-ASCII external token: UnicodeEncodeError
```

### D03 / D04 竞品事务与文件清理

来源：`probe-competitive.log`。

```text
Invalid category PATCH status: 422 submission status after: 待审核 attachment category: old
Second upload invalid status: 413 save attempts: 2 cleanup calls: 0
```

### D05 / B03 审批字段及重复请求

来源：`probe-form.log`。

```text
ACCEPTED {'n': 'NaN', 's': 'NotAnOption', 'd': '2026-02-31', 'p': 'does-not-exist'}
ACCEPTED {'n': 'Infinity', 's': 'NotAnOption', 'd': '2026-02-31', 'p': 'does-not-exist'}
Identical submission retry: 2 creates; distinct IDs: True
```

### D06 帮助旧草稿覆盖

来源：`probe-help.log`。

```text
first HTTP 200 second HTTP 200 stored title 需要协助处理合同 stored details Editor B new details A title lost True
```

### D07 开发项目旧草稿覆盖

来源：`probe-dev-concurrency.log`。

```text
both updates returned 1 1 stored Old name B new summary A name lost True
```

### D08 原型需求旧草稿覆盖

来源：`probe-prototype-concurrency.log`。

```text
first HTTP 200 second HTTP 200 stored 需求测试 B new summary A title lost True
```

### D09 商城模板非有限数值

来源：`probe-mall.log`。

```text
NaN accepted {'room': nan} nan finite False
strict JSON rejected: Out of range float values are not JSON compliant
Infinity accepted {'room': inf} inf finite False
strict JSON rejected: Out of range float values are not JSON compliant
-Infinity accepted {'room': -inf} -inf finite False
strict JSON rejected: Out of range float values are not JSON compliant
```

### D11 奖励后退丢稿

来源：`probe-reward-browser.log`。

```text
width 1440 before back title Audit unsaved draft
after back path /reward/ visible title fields 0 discard dialog 0
after forward title "" pageErrors []
width 390 before back title Audit unsaved draft
after back path /reward/ visible title fields 0 discard dialog 0
after forward title "" pageErrors []
```

### B01 竞品旧数据的代理名称判断

来源：`probe-competitive-legacy.log`。

```text
proxy target reads operator legacy row: True
proxy target reads target legacy row: False
proxy target reads operator modern row: False
```

审批探测中另试过数值 -1、101，但没有把它们认定为业务范围违规；真实字段契约未要求该数值范围。审批幂等复现模拟持久化创建调用；竞品文件清理复现模拟物理存储，其他项目的验证边界见主报告。

## 与在线运行文件比对

只读取容器内指定文件计算 SHA-256，没有读取凭据或业务数据。以下 10 个文件均一致，不推断其他文件也一致。

| 应用 | 文件 | SHA-256（本地 = 容器） |
| --- | --- | --- |
| production-order-new | `production_order_new_api/api/common.py` | `43ed474ec53daa91afca3af7632993deebae4af87b1b8c4d23b371a30bc18f87` |
| cable-mall | `cable_mall/views.py` | `26f45c9fd78aed1b76572ae9d8fd0ea41da754177317992427831db2b4c21888` |
| cable-mall | `cable_mall/models.py` | `e6c6c1a8c84d22fcdcf1a501a3d2e15bc750efa6f8f40fd2570a1bf818e37b1c` |
| competitive | `competitive_vue_api/submission_views.py` | `c9496a1a0d1d49cd374b3b37989445402ee79b867264ce9af53715c499c642a2` |
| competitive | `competitive_vue_api/view_helpers.py` | `dfecd45ee77dfb61d8572b7217a6df07c154ef3f8b52faedfdd733ecb79a29f3` |
| help | `help_api/views.py` | `58142884ddc211ecdba2889247b8b24e02b4c691670e80d14601f8255640db02` |
| form-designer | `form_designer_api/services.py` | `74dc57b38f007a1f1da813604de7a8996b68125d95e93c4bcec99e8dc42c6513` |
| form-designer | `form_designer_api/views.py` | `f1558bafa65976e8d4fc74a100ecc60d7b091e299fec62c5bb867022946196ff` |
| maijie-mall | `maijie_mall_api/views_templates.py` | `4c8036f7b20ec8d2b27c5c6b7bc0c268b02257fbd5412d988aa3199c3006e2d3` |
| dev-management | `dev_management_api/projects/services.py` | `b3596e16bd1fc48ca6176a32455868c116937de56af1cfbcf3b26b436ec4d4cb` |

## 测试日志摘要

按适用环境选择一次结果，重复执行不累计为额外覆盖。首轮隔离配置不匹配造成的失败不算产品缺陷。

| 应用 | 日志 | 框架报告用例数 | 结果 |
| --- | --- | --- | --- |
| help | `test-help.log` | 27 | OK |
| reward | `test-reward.log` | 29 | OK |
| feedback | `test-feedback.log` | 188 | OK (skipped=9) |
| after-sales-2 | `test-after-sales-2.log` | 486 | FAILED (failures=2, errors=1, skipped=7) |
| task-management | `test-task-management.log` | 987 | FAILED (failures=3, skipped=10) |
| portal | `test-portal.log` | 11 | OK |
| competitive | `container-test-competitive.log` | 72 | OK |
| maijie-mall | `container-test-maijie-mall.log` | 707 | FAILED (failures=1, skipped=8) |
| maijie-expense | `container-test-maijie-expense.log` | 212 | OK (skipped=3) |
| crm | `container-test-crm.log` | 892 | FAILED (failures=8, errors=16, skipped=4) |
| product-archive | `container-test-product-archive.log` | 471 | FAILED (failures=10) |
| procurement-intelligence | `container-test-procurement-intelligence.log` | 77 | FAILED (errors=1, skipped=1) |
| production-order-new | `container-test-production-order-new.log` | 419 | OK (skipped=2) |
| cable-mall | `container-test-cable-mall.log` | 23 | OK |
| starter-app | `container-test-starter-app.log` | 32 | OK (skipped=1) |
| prototype-management | `container-test-prototype-management.log` | 185 | FAILED (failures=57, errors=4, skipped=12) |
| auth | `container-test-auth-rerun.log` | 228 | OK (skipped=1) |
| form-designer | `pg-test-form-designer.log` | 128 | OK |
| warehouse-management | `test-warehouse-management.log` | 474 | FAILED (failures=4, errors=15, skipped=23) |

仓库表内为完整结束的 SQLite 首轮，含 PostgreSQL 专用功能不适用及依赖缺失问题；PostgreSQL 全量执行达到 480 秒上限，不能据此声称完整通过。后续补充结果在下方登记。

## 重现入口与隔离方式

脚本保存在 `/tmp/mj-platform-audit-20261112/`；这是审查临时材料，非仓库业务代码或回滚备份。主要入口：

- `run_isolated.py`：SQLite 内存、临时媒体、locmem 缓存、假 Secret、网络阻断。
- `run_container_batches.py`：按应用取现有镜像依赖，挂载当前源码为只读；`--network none --read-only`，不挂生产卷。
- `run_pg_batches.py`：临时 PostgreSQL，数据只在 tmpfs；与外网隔离，只让测试容器通过独立网络空间访问。
- `probe_cable.py` / `probe_order.py` / `probe_form.py` / `probe_competitive.py` / `probe_help.py` / `probe_mall.py` / `probe_concurrency.py` / `probe_competitive_legacy.py`：对应上面的定向复现。
- `probe_reward_browser.mjs`：当前 Reward App、Chromium、1440/390 宽度，API mock，无真实业务提交。

## 工作树边界

开始时记录了 5,715 个源码路径的 SHA-256；后续对比有 12 个已存在源码路径在其他并行任务中变化，涉及任务管理前端、商城异常审核和报销返回入口/manifest。本任务没有编辑这些业务文件，也没有恢复或提交其他任务的修改。完整路径清单：`source-changes-during-audit.json`。商城台账后续 012 为其他任务的发布记录，已保留。

本任务仓库文档范围：本报告、主报告、商城台账 011 及总览对应行。

## 最终补充结果

### 仓库 PostgreSQL 分段结果

- 全量发现 474 项，480 秒达到审查超时上限。超时前输出 453 个成功标记，无失败/错误标记；原始日志 `pg-test-warehouse-management.log`。
- 按相同测试发现顺序定位第 454 项起的剩余 21 项，独立测试库 `test_audit_wh_tail` 重跑；`Ran 21 tests in 60.010s — OK`，日志 `pg-test-warehouse-tail.log`。
- 后一组包含分类编号并发、导入幂等、重复批量过账、单笔与批量共享库存防超扣、权限快照锁、采购发件事务、来源撤回与质检竞争、并发收货/出库等。
- 第 454 项是历史物料迁移冲突保护测试；分项成功说明不能把全量超时直接认定为产品锁死。整套运行耗时仍应纳入回归执行预算。

### 开发管理 PostgreSQL

`pg-test-dev-management.log`：`Ran 844 tests in 375.905s — FAILED (failures=8, errors=36)`。

这些失败没有合并当成 44 个业务 Bug。外连接锁错误归为 D12；其他项按下表保留，尚未独立复验的项不下线上故障结论。

| 组别 | 失败/错误及子用例条数 |
| --- | --- |
| 软件需求外连接锁（D12） | 13 |
| 内部文件响应/连接生命周期待核对 | 12 |
| 迁移后缺列/旧约束和 fixture 污染待核对 | 10 |
| 归属转换、版本删除竞争等待核对 | 3 |
| 隔离环境 Auth 目录未配置 | 2 |
| 与当前参与者权限、负责人非必填规则冲突 | 2 |
| 审计字段顺序断言 | 1 |
| 隔离 memory broker 与 Redis 字符串断言不同 | 1 |

逐项标识：


- 内部文件/连接生命周期待核对：`ERROR: test_renamed_main_and_recursive_descendants_are_scoped_before_pagination (dev_management_api.tests.test_internal_main_versions.InternalMainVersionTests.test_renamed_main_and_recursive_descendants_are_scoped_before_pagination)`
- 内部文件/连接生命周期待核对：`ERROR: test_chunked_transfer_and_cancelled_or_unconsumed_response_close_storage (dev_management_api.tests.test_internal_product_versions.InternalVersionFileTests.test_chunked_transfer_and_cancelled_or_unconsumed_response_close_storage)`
- 内部文件/连接生命周期待核对：`ERROR: test_custom_product_file_cannot_be_read_as_archive_product (dev_management_api.tests.test_internal_product_versions.InternalVersionFileTests.test_custom_product_file_cannot_be_read_as_archive_product)`
- 内部文件/连接生命周期待核对：`ERROR: test_deleted_version_attachment_and_retention_links_are_404 (dev_management_api.tests.test_internal_product_versions.InternalVersionFileTests.test_deleted_version_attachment_and_retention_links_are_404)`
- 内部文件/连接生命周期待核对：`ERROR: test_file_reads_reauthenticate_service_and_reject_without_opening_storage (dev_management_api.tests.test_internal_product_versions.InternalVersionFileTests.test_file_reads_reauthenticate_service_and_reject_without_opening_storage)`
- 内部文件/连接生命周期待核对：`ERROR: test_html_is_raw_sandboxed_and_does_not_create_public_script_urls (dev_management_api.tests.test_internal_product_versions.InternalVersionFileTests.test_html_is_raw_sandboxed_and_does_not_create_public_script_urls)`
- 内部文件/连接生命周期待核对：`ERROR: test_inactive_branch_files_remain_available_by_default (dev_management_api.tests.test_internal_product_versions.InternalVersionFileTests.test_inactive_branch_files_remain_available_by_default)`
- 内部文件/连接生命周期待核对：`ERROR: test_missing_storage_file_is_json_404 (dev_management_api.tests.test_internal_product_versions.InternalVersionFileTests.test_missing_storage_file_is_json_404)`
- 内部文件/连接生命周期待核对：`ERROR: test_preview_and_download_stream_using_storage_with_safe_headers (dev_management_api.tests.test_internal_product_versions.InternalVersionFileTests.test_preview_and_download_stream_using_storage_with_safe_headers)`
- 内部文件/连接生命周期待核对：`ERROR: test_unexpected_errors_use_uniform_json_without_storage_details (dev_management_api.tests.test_internal_product_versions.InternalVersionFileTests.test_unexpected_errors_use_uniform_json_without_storage_details)`
- 内部文件/连接生命周期待核对：`ERROR: test_wrong_product_version_or_attachment_and_unlinked_files_are_404 (dev_management_api.tests.test_internal_product_versions.InternalVersionFileTests.test_wrong_product_version_or_attachment_and_unlinked_files_are_404)`
- 隔离环境目录未配置：`ERROR: test_review_rejection_resubmission_and_approval (dev_management_api.tests.test_mall_category_requirements.MallCategoryRequirementTests.test_review_rejection_resubmission_and_approval)`
- 隔离环境目录未配置：`ERROR: test_review_rechecks_locked_stage_and_rolls_back_when_audit_fails (dev_management_api.tests.test_mall_requirements.MallRequirementTransitionTests.test_review_rechecks_locked_stage_and_rolls_back_when_audit_fails)`
- 软件需求外连接锁（D12）：`ERROR: test_inactive_matching_product_does_not_allow_new_software_but_other_product_works (dev_management_api.tests.test_project_products.ProjectProductsTests.test_inactive_matching_product_does_not_allow_new_software_but_other_product_works)`
- 软件需求外连接锁（D12）：`ERROR: test_secondary_product_moves_validate_the_whole_collection_and_rollback (dev_management_api.tests.test_project_products.ProjectProductsTests.test_secondary_product_moves_validate_the_whole_collection_and_rollback)`
- 软件需求外连接锁（D12）：`ERROR: test_software_matches_any_product_removal_conflict_clear_and_history (dev_management_api.tests.test_project_products.ProjectProductsTests.test_software_matches_any_product_removal_conflict_clear_and_history)`
- 软件需求外连接锁（D12）：`ERROR: test_audit_failure_rolls_back_manual_relation_and_stage (dev_management_api.tests.test_project_requirement_sync.ProjectRequirementSyncTests.test_audit_failure_rolls_back_manual_relation_and_stage) (kind='software')`
- 软件需求外连接锁（D12）：`ERROR: test_deleted_projects_and_requirements_do_not_override_live_records (dev_management_api.tests.test_project_requirement_sync.ProjectRequirementSyncTests.test_deleted_projects_and_requirements_do_not_override_live_records) (kind='software')`
- 软件需求外连接锁（D12）：`ERROR: test_formal_acceptance_has_priority_and_removal_recalculates_remaining_manual_projects (dev_management_api.tests.test_project_requirement_sync.ProjectRequirementSyncTests.test_formal_acceptance_has_priority_and_removal_recalculates_remaining_manual_projects) (kind='software')`
- 软件需求外连接锁（D12）：`ERROR: test_manual_link_permissions_and_software_product_scope_remain_enforced (dev_management_api.tests.test_project_requirement_sync.ProjectRequirementSyncTests.test_manual_link_permissions_and_software_product_scope_remain_enforced)`
- 软件需求外连接锁（D12）：`ERROR: test_manual_link_updates_stage_response_and_audit_without_becoming_conversion (dev_management_api.tests.test_project_requirement_sync.ProjectRequirementSyncTests.test_manual_link_updates_stage_response_and_audit_without_becoming_conversion) (kind='software')`
- 软件需求外连接锁（D12）：`ERROR: test_manual_unlink_recalculates_remaining_projects_and_last_unlink_preserves_stage (dev_management_api.tests.test_project_requirement_sync.ProjectRequirementSyncTests.test_manual_unlink_recalculates_remaining_projects_and_last_unlink_preserves_stage) (kind='software', batch=False)`
- 软件需求外连接锁（D12）：`ERROR: test_manual_unlink_recalculates_remaining_projects_and_last_unlink_preserves_stage (dev_management_api.tests.test_project_requirement_sync.ProjectRequirementSyncTests.test_manual_unlink_recalculates_remaining_projects_and_last_unlink_preserves_stage) (kind='software', batch=True)`
- 软件需求外连接锁（D12）：`ERROR: test_multiple_manual_projects_aggregate_stages_independent_of_update_order (dev_management_api.tests.test_project_requirement_sync.ProjectRequirementSyncTests.test_multiple_manual_projects_aggregate_stages_independent_of_update_order) (kind='software')`
- 软件需求外连接锁（D12）：`ERROR: test_project_create_synchronizes_initial_manual_associations (dev_management_api.tests.test_project_requirement_sync.ProjectRequirementSyncTests.test_project_create_synchronizes_initial_manual_associations) (kind='software')`
- 软件需求外连接锁（D12）：`ERROR: test_project_requirement_reads_include_summary_priority_and_creation_time (dev_management_api.tests.test_project_requirement_sync.ProjectRequirementSyncTests.test_project_requirement_reads_include_summary_priority_and_creation_time) (kind='software')`
- 迁移测试后schema/fixture污染待核对：`ERROR: test_last_link_removal_commits_before_new_requirement_classifies (dev_management_api.tests.test_archive_requirement_classification.ArchiveClassificationConcurrencyTests.test_last_link_removal_commits_before_new_requirement_classifies)`
- 迁移测试后schema/fixture污染待核对：`ERROR: test_new_software_requirement_is_converted_when_last_link_is_removed (dev_management_api.tests.test_archive_requirement_classification.ArchiveClassificationConcurrencyTests.test_new_software_requirement_is_converted_when_last_link_is_removed)`
- 迁移测试后schema/fixture污染待核对：`ERROR: test_backfills_actual_operator_from_create_audit_and_falls_back_to_author (dev_management_api.tests.test_migrations.ProductCommentAcknowledgementMigrationTests.test_backfills_actual_operator_from_create_audit_and_falls_back_to_author)`
- 迁移测试后schema/fixture污染待核对：`ERROR: test_concurrent_approval_transfers_review_only_once (dev_management_api.tests.test_requirement_product_transfer.RequirementProductTransferConcurrencyTests.test_concurrent_approval_transfers_review_only_once)`
- 迁移测试后schema/fixture污染待核对：`ERROR: test_concurrent_conversion_retries_create_one_counterpart_and_one_audit_pair (dev_management_api.tests.test_requirement_product_transfer.RequirementProductTransferConcurrencyTests.test_concurrent_conversion_retries_create_one_counterpart_and_one_audit_pair)`
- 迁移测试后schema/fixture污染待核对：`ERROR: test_stale_forward_retry_and_reverse_conversion_do_not_deadlock (dev_management_api.tests.test_requirement_product_transfer.RequirementProductTransferConcurrencyTests.test_stale_forward_retry_and_reverse_conversion_do_not_deadlock)`
- 迁移测试后schema/fixture污染待核对：`ERROR: test_attachment_commit_waits_for_delete (dev_management_api.tests.test_version_main_delete.VersionMainDeleteConcurrencyTests.test_attachment_commit_waits_for_delete)`
- 迁移测试后schema/fixture污染待核对：`ERROR: test_parallel_default_refresh_after_delete_creates_only_one_replacement (dev_management_api.tests.test_version_main_delete.VersionMainDeleteConcurrencyTests.test_parallel_default_refresh_after_delete_creates_only_one_replacement)`
- 迁移测试后schema/fixture污染待核对：`ERROR: test_subbranch_delete_preserves_concurrent_parent_version_insert (dev_management_api.tests.test_version_main_delete.VersionMainDeleteConcurrencyTests.test_subbranch_delete_preserves_concurrent_parent_version_insert)`
- 迁移测试后schema/fixture污染待核对：`ERROR: test_subbranch_delete_serializes_child_insert (dev_management_api.tests.test_version_main_delete.VersionMainDeleteConcurrencyTests.test_subbranch_delete_serializes_child_insert)`
- 其他断言或契约待核对：`FAIL: test_direct_match_roundtrip_preserves_identity_and_attachment (dev_management_api.tests.test_archive_requirement_classification.ArchiveClassificationTests.test_direct_match_roundtrip_preserves_identity_and_attachment)`
- 审计字段输出顺序断言：`FAIL: test_audit_list_returns_change_summary_and_detail_returns_values (dev_management_api.tests.test_domain.DevelopmentManagementDRFTests.test_audit_list_returns_change_summary_and_detail_returns_values)`
- 与现行业务规则冲突的旧断言：`FAIL: test_pending_mall_review_allows_unplanned_and_preserves_other_required_fields (dev_management_api.tests.test_domain.DevelopmentManagementDRFTests.test_pending_mall_review_allows_unplanned_and_preserves_other_required_fields)`
- 内部文件/连接生命周期待核对：`FAIL: test_kind_and_product_isolation_on_every_attachment_read (dev_management_api.tests.test_internal_main_versions.InternalMainVersionTests.test_kind_and_product_isolation_on_every_attachment_read)`
- 与现行业务规则冲突的旧断言：`FAIL: test_participant_permissions_and_all_product_visibility (dev_management_api.tests.test_project_products.ProjectProductsTests.test_participant_permissions_and_all_product_visibility)`
- 隔离broker与断言不一致：`FAIL: test_catalog_refresh_uses_dedicated_queue_and_five_minute_schedule (dev_management_api.tests.test_product_directory.ProductCatalogCeleryTests.test_catalog_refresh_uses_dedicated_queue_and_five_minute_schedule)`
- 其他断言或契约待核对：`FAIL: test_delete_waits_for_version_insert_and_includes_committed_content (dev_management_api.tests.test_version_main_delete.VersionMainDeleteConcurrencyTests.test_delete_waits_for_version_insert_and_includes_committed_content)`
- 其他断言或契约待核对：`FAIL: test_version_insert_waits_for_delete_and_rechecks_liveness (dev_management_api.tests.test_version_main_delete.VersionMainDeleteConcurrencyTests.test_version_insert_waits_for_delete_and_rechecks_liveness)`


### D12 全新 PostgreSQL 单项复验

`pg-focused-dev-management.log`：只运行 `ProjectProductsTests.test_inactive_matching_product_does_not_allow_new_software_but_other_product_works`，全新数据库，无此前迁移/连接生命周期用例。

```text
projects/services.py:1325 -> _set_software_defects
projects/services.py:718 -> iterate queryset
NotSupportedError: FOR UPDATE cannot be applied to the nullable side of an outer join
Ran 1 test in 0.193s
FAILED (errors=1)
```

此结果把 D12 与全量测试的连接已关闭、旧 schema 等其他失败区分开。问题尚未修复。

审查结束：2026-11-12 17:58:37（北京时间）。本任务临时数据库及测试容器已清理；未对正式服务部署或写入生产业务数据。
