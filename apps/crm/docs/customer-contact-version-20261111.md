# 联系人保存与客户版本同步

状态：2026-11-11 代码已完成，未正式部署。用户本次要求修复 bug，不恢复历史业务数据。

## 问题与修复

联系人保存会同步客户主联系人姓名、电话，并更新客户 `updated_at`。原接口只返回联系人及联系人版本，桌面详情仍持有旧客户 `updatedAt`。下一次编辑地址等基础字段时，后端因此返回 409，形成自己刚保存就与自己冲突的情况。

本次修改：

- `POST /api/crm/customers/{id}/contacts` 可选接收客户 `updatedAt`。在原有客户行锁内、任何联系人或历史记录写入前校验；联系人 `revision` 校验仍保留。
- 成功响应保留 `items`、`revision`，新增 `customer: {id, updatedAt, contact, phone}`。联系人版本在同一事务内取值，避免事务外查询到下一次写入的版本却返回本次联系人数据。
- 桌面 `saveCustomerContacts(id, rows, {customer, deleteIds})` 为持有客户快照的调用者提交版本，并只同步已通过本次请求校验的客户对象版本和联系人摘要；仍返回联系人数组。不会根据 409 或额外 GET 替换旧版本，不自动覆盖冲突。
- 主客户详情及客户、拜访、商机内的三个本地客户详情入口接入。联系人保存后，下游画像或评级失败时，现有保存流程保留草稿和已保存节点状态；重试不再因自己的联系人写入触发客户冲突。
- 手机页面、手机请求构造不变。未传客户版本的旧调用保持原有联系人版本校验语义；权限、软删除和审计保留。

没有修改客户业务数据、执行迁移、恢复备份或部署生产容器。工作区预览自动加载前端源码，但它仍连接生产 API，完整修复需发布本次后端及前端。

## 验证

证据目录：`.codex-artifacts/crm-contact-save-version-20261111/`。

1. 隔离 PostgreSQL：27 项通过，涵盖新增 7 项联系人版本测试、区域客户授权和客户池/公海统一规则。以当前正式后端镜像为基线，挂载本次 `views.py` 与测试；隔离数据库禁用外部网络，不带生产密钥。
2. 实际 Vue 客户详情、模拟业务 API：1440/1024 各 7 个场景通过：仅联系人后续保存、基础字段与联系人同次保存、画像失败重试、评级失败重试、他人先改客户、他人后改客户、联系人并发冲突。验证草稿保留、失败重试不重复写入，以及真实冲突不能被再次点击保存绕过。
3. 完整桌面及手机工商客户入口回归通过；手机页面、名称查询、保存及取消原行为保留。
4. 前端生产构建通过。用构建资源及模拟业务接口重现原问题路径，在 1440/1024 验证公海客户保存联系人后继续改地址成功，关闭重新打开仍保留，控制台错误为零。测试没有请求生产业务 API。
5. `git diff --check` 通过；前端预览服务 active。

命令：

```sh
bash .codex-artifacts/crm-contact-save-version-20261111/backend-check.sh crm_api.tests.test_customer_contact_versions.CustomerContactVersionTests crm_api.tests.test_customer_territory_access.CustomerTerritoryAccessTests crm_api.tests.test_unified_customer_status
node --test --test-name-pattern='联系人保存后的版本同步' apps/crm/frontend/tests/customer-detail-tabs.browser.test.mjs
node --test apps/crm/frontend/tests/customer-registry.browser.test.mjs
npm --prefix apps/crm/frontend run build -- --outDir /usr/local/mj_program_platform/.codex-artifacts/crm-contact-save-version-20261111/dist
node .codex-artifacts/crm-contact-save-version-20261111/built-contact-version.mjs
```

验证边界：`customer-detail-tabs.browser.test.mjs` 原有综合页面用例仍定位已被旧需求移除的“测试客户登记信息，去登记”按钮，本次完整运行在该步骤超时。没有据此修改日志界面或宣称旧综合用例全过；新增的版本专项用例、独立工商入口回归和实际构建资源检查均通过。首次新增专项测试曾在页面 reload 后重置模拟数据库，已改为检查服务端模拟存储及重新进入编辑，实际构建测试另覆盖关闭重开。首次后端 fixture 缺少必填分类，已补齐测试客户字段后重跑通过。
