# 待审核硬件需求的通过按钮拆分（2026-11-26）

状态：统一前端预览，未正式部署。

预览入口：<https://oa.hzmaijie.com:4433/__preview/start?app=dev-management>，沿用现有登录、生产 API、业务权限和审计。

## 功能

- “通过并排期”：打开原待审核编辑表单；确认后使用一次审核事务保存字段并进入“排期中”。类型、优先级和执行月份仍按原规则校验，允许“待规划”，负责人保持可空。
- “仅通过”：查看态直接审核进入“未排期”，请求仅带审核决定和方式，不发送空字段覆盖已有数据；编辑态可将当前输入与审核一并提交，允许类型、优先级尚未填写。后续排期通过原补充信息弹窗及编辑流程完成。
- 编辑态仍保留取消、保存修改、驳回，以及选中软件归属后的“确认通过并转软件”。保留原草稿离开保护、提交锁、失败输入和审核冲突刷新。
- 两种方式继续要求 `requirement.edit`、`requirement.review` 和需求对象管理权限。一次审核只产生一条审核审计；直接排期的审核同样计入商城统计的“通过”，后续跨类型转换沿用相同结果来源。

## 接口与兼容

扩展原 `POST /api/dev-management/requirements/{id}/review`，增加可选 `approvalMode=approveOnly|schedule`。省略时保留旧审核行为（校验类型、优先级，进入未排期）；驳回不能携带该字段。没有新增接口、数据库字段或迁移。

`GET /api/dev-management/metadata` 的 `requirements.workflow.approvalModes` 声明支持方式。新前端面对旧后端时提示“当前服务尚未支持分开审核与排期，请在配套后端发布后重试”，不发送写入，不模拟成功。统一预览在配套后端正式发布之前可查看新入口、进入编辑及验证保护逻辑；真实审核新行为需前后端一并发布后生效。原软件转换路径保持现有服务兼容。

仅修改在线 App；已交付离线 HTML、样本和清单未重新生成。其他工作树修改保留。

## 验证与证据

证据目录：`.codex-artifacts/requirement-review-split-20261126/`。

- `unit.log`：审核 API 实际请求载荷及关联排期单元测试 12/12 通过，覆盖仅通过不清空字段、排期方式与表单提交契约。
- `browser.log`：待审核编辑、两种审核、失败重试、提交锁、权限、旧后端保护、原讨论行为，共 23/23 通过。检查 1440×960、1024×768，原套件亦覆盖 768px、390px 统一桌面布局。
- `quick-schedule-flow.log`：补充“仅通过 → 去补充 → 填写类型／优先级 → 保存并排期”完整模拟写入流程，两种桌面尺寸通过（4 项通过，9 项不匹配筛选条件而跳过）。
- `preview.log`：统一预览源站 `http://127.0.0.1:22001` 的真实 App 与真实 API 适配层验证，含父测试 4/4 通过；验证排期、仅通过的实际请求字段，以及旧后端无写入保护。独立浏览器上下文拦截全部 `/api/` 请求，生产业务写入为 0；开发 HMR 通道仅在测试上下文保持本地，不修改网关。
- `backend.log`：隔离容器使用当前源码、内存 SQLite、完整迁移及禁用网络，共 78 项，75 通过、3 项 PostgreSQL 专用并发测试明确跳过。覆盖审核方式、后续排期、全局／对象权限、冲突、审计失败事务回滚、原审核、商城统计、跨类型转换和 metadata。
- `transfer-browser-final.log`：原软硬件归属转换浏览器回归的 32 个子用例中 30 个通过，2 个在审核提交之前等待“修改”／“编辑”入口超时（计入父测试为 30 通过、3 失败）。三个“通过并转软件”提交场景均通过。旧“通过”定位更新为“通过并排期”，767px 的已废弃手机选框断言改为验证统一桌面选择保持。
- `transfer-focused.log`：单独复核上述两个超时场景及三个软件审核提交场景，5 个子用例全部通过（含父测试 6 通过，27 项未匹配筛选而跳过）。全套首次结果仍保留，未宣称全部回归一次通过；稳定性按 `DM-TEST-20261126-05` 跟踪。
- `build.log`：在线前端验证构建通过（30.55 秒）；产物仅写入该证据目录，不用于替换生产资源。
- `review-actions-{1440,1024}.png` 和 `preview-review-{1440,1024}.png`：人工查看两种桌面尺寸，底部按钮完整可达，沿用既有样式。

初次浏览器检查补齐了确认弹窗的 `alertdialog` 角色定位，以及真实 App 的只读目录偏好测试响应。跨类型旧套件中已移除手机控件的断言已更新为当前统一桌面契约。未通过更改业务权限或生产数据解决测试问题。

## 复现

```bash
node --test apps/dev-management/frontend/src/api/requirement-review.test.js apps/dev-management/frontend/src/components/product-development/requirement-pending-transition.test.js
node --test apps/dev-management/frontend/tests/mall-pending-edit.browser.test.mjs
node --test apps/dev-management/frontend/tests/requirement-product-transfer.browser.test.mjs
DEV_MANAGEMENT_REVIEW_PREVIEW=http://127.0.0.1:22001 node --test apps/dev-management/frontend/tests/requirement-review-split.browser.test.mjs
npm --prefix apps/dev-management/frontend run build -- --outDir /usr/local/mj_program_platform/.codex-artifacts/requirement-review-split-20261126/build --emptyOutDir
git diff --check -- apps/dev-management
```

功能实现已完成，正式发布尚未执行；发布时须同时上线审核后端和前端，无数据迁移。未新增业务技术债务或临时业务实现；新增产品归属浏览器测试稳定性跟踪。测试使用隔离数据，未执行生产写入或完整生产登录链路验收；PostgreSQL 实际并发为后续发布验证边界，建议沿用既有候选镜像专项回归。其他既有全量测试问题继续按 `TECHNICAL_DEBT.md` 跟踪。
