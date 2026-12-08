# 审批时修改价格内容（2026-11-30 实现记录）

当前 A0确定、价格发布审批人在流程弹窗中可直接修改有编辑权限的价格字段。A0确定显示到 A0，价格发布显示全部价格列；自动计算价及毛利率继续按规则计算。BOM核定备注在后续阶段只读，A0确定只能补充自己的备注，价格发布读取两份备注。

价格修改随“确认A0价格”或“通过并发布”一起提交。修改及审批处于同一事务；最后一级通过才写入正式产品档案。关闭、切换页面等离开路径保留未保存保护；请求失败保留本地输入。退回放弃本次未提交的价格修改，A0备注仍按现有退回操作保存；退回确认文字明确说明价格修改会被放弃。

审批中只可调整当前流程已有产品，不能增删产品或更换发起阶段。后续审批人可以调整前序价格，系统记录本次修改前后的值、阶段、人员与时间；前序审批记录保留。正式产品内容冲突须退回发起人核对，不能在审批时直接覆盖新正式值。

## API

流程详情新增 `canEditApproval`，与发起人草稿 `canEdit` 分开。只有当前阶段待办人满足产品及字段授权时才返回可编辑能力。

`POST /api/product-archive/price-change-flows/<id>/actions/` 的 `approve` 操作可携带 `products`，包含完整既有产品集合。条目沿用 `productId`、`productRevision`、`priceInfo`、`remark`、`a0Remark`。

此时 `priceInfo` 是相对已保存流程 `after` 的补丁：未出现的字段保留上阶段修改；显式传入正式原值可撤销对应变更。前端在打开详情时保留已保存快照，逐字段比较生成补丁，避免恢复原值时遗漏提交。备注修改限当前阶段，不能通过兼任多个角色修改历史备注。不得同时携带 `a0Remarks`；旧客户端的独立 A0备注操作保持兼容。

服务端在锁定流程及产品后重新校验审批人、流程修订号、产品修订号、正式源、产品集合、产品域与字段权限，再保存修改并推进或发布。任何校验或审计失败均回滚整批操作，不改变已存审批与正式价格。无新增字段、表或迁移。

## 验证与发布边界

前端单测覆盖审批补丁保留已有变更、显式恢复原价、数字等价、清空与零、只读字段排除和完整产品集合。后端使用隔离 SQLite 内存数据库，浏览器使用独立测试身份、临时数据库和全部 API 路由隔离，不写入生产业务数据。

本轮验证通过：前端价格相关单测29项、后端流程测试50项、浏览器定向回归4项，配置构建通过。后端额外验证审批修改审计按当时产品域和当前访问、字段权限过滤，产品跨域后旧记录仍受保护，数据库保留完整审计。浏览器覆盖两个审批阶段直接编辑、显式恢复原价、保存失败保留输入、退回取消及放弃价格修改、最终批量发布及提交中保护。截图位于 `/tmp/mj-price-approval-edits-browser/`。

```bash
DB_ENGINE=sqlite SQLITE_NAME=:memory: PYTHONPATH=packages/platform-backend \
  .local/venvs/product-archive-versions/bin/python \
  apps/product-archive/backend/manage.py test product_archive.test_price_change_flows \
  --noinput --verbosity 1

node --test apps/product-archive/frontend/tests/price-change-flows.test.js \
  apps/product-archive/frontend/tests/price-change-price-calculation.test.js \
  apps/product-archive/frontend/tests/product-price-calculation.test.js
```

前端构建显式使用 `server.env.docker`：

```bash
python3 scripts/frontend-release.py build --app product-archive \
  --env-file server.env.docker --source-root /usr/local/mj_program_platform \
  --out-dir /tmp/mj-price-approval-edit-build.cc6Hw3
```

审批时修改价格随按产品处理的阶段队列正式上线。当前页面和接口见[阶段产品说明](price-change-stage-products-20261130.md)，版本和上线验证见[发布记录](price-change-stage-products-release-20261130.md)。
