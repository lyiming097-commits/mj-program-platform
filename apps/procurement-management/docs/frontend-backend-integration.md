# 采购管理首轮前后端联调

日期：2026-10-26。范围限 `apps/procurement-management/`，以 V2.3 原型和已有采购任务后端为边界。本轮未部署、未迁移开发业务库、未导入样例、未改真实岗位或其他 App。

默认入口为 `http://127.0.0.1:18081/procurement-management/`，前端直接调用采购后端，不使用本地样例承接失败请求。采购 App 固定使用后端数据模式；历史 URL 中的 `preview=1` 仅作同页清理，不切换数据源。

## 已接入范围

| 页面或链路 | 当前实现 | 边界 |
| --- | --- | --- |
| 登录与岗位 | 平台真实 session、`access/me`、`access/people`，使用稳定员工/部门 ID | Auth 系统白名单自动获得采购最高业务权限；普通应用管理员仍需业务授权 |
| 应用权限 | 应用管理员及管理、采购、经办、销售、生产、财务六岗位，复用平台三段权限布局 | 保存岗位时保留其他岗位及排除规则，核对配置和组织版本；采购业务设置独立 |
| 需求与接单 | 内部、备库、采购需求新增/修改；来源退回；管理审批、逐产品分工、指定负责人接收 | 销售来源及多来源任务不在采购页面直接改来源；已接收来源不可编辑 |
| 采购需求表格 | 原型标准/简版字段映射；金额数量以字符串提交 | `supplierContact` 映射到行 `customRequirements.supplierContact`，重新打开时恢复，不覆盖其他定制字段 |
| BOM 拆料 | 真实 BOM 预览、确认和采购/生产/委外等草稿分流 | 末级行处理，父项汇总；先安排本账套可用量，再处理缺口；库存来源唯一时自动选择，多仓来源拆分待接入 |
| 普通采购合同 | 草稿新增/编辑、服务器合同版本、审批提交、指定人审批和下单 | 编辑某一行保留同单其他行及稳定 ID；人员或内容变化使生成版本失效 |
| 合同预览 | 先保存并生成服务器版本，再按服务器编号渲染 | 当前 PDF 模板只支持单行；多行禁止不完整预览/导出；附件上传待接入 |
| 到货与退货 | 预计到货、跟进日期、延期原因、跟进备注、退货申请 | 到货/验收/异常/合格入库仅读仓库快照；退货物流、撤销和处理结果前端尚未接入 |
| 库存与备库 | 真实库存和参数读取、库存参数保存、备库需求创建 | 可用量使用后端口径，不重复扣待检；占用/调拨仅为采购计划，不改仓库库存 |
| 表格和账套偏好 | 当前用户 `workbench/preferences` 持久化并按版本保存 | 全部账套汇总只读，偏好不授予业务权限 |
| 来源、技术和生产 | 来源、定制要求、生产草稿及已有回执的只读投影 | 没有技术结论或后续事实时显示待回传，不因缺少记录推断装配完成 |
| 供应商及 BOM 管理 | 真实供应商和 BOM 目录只读展示 | 往来账、合作约定、BOM 维护尚未接入 |

车间排单、采购结算（付款/进项发票/辅费）和任务提醒/聊天使用真实接口；采购业务设置通过公共 `settings/global` 接口保存唯一配置，`settings/business?ledgerId=...` 仅作为兼容读取接口。账套维护通过独立主数据接口完成。委外草稿可读取，委外合同字段编辑、采购关联调整、产品就地修改和附件上传当前不提交。保留的原型模块不会在真实模式下执行本地写入并提示成功。

## 状态和接口约定

- `data/procurement-gateway.js` 统一处理真实接口及分页，列表按 `pageSize=100` 遍历全部页；`data/server/` 分离任务、采购、库存、BOM、人员及表单映射。
- 页面打开只读取已有 BOM run 或调用不持久化的 preview，不自动创建业务单据。只有具备写权限的任务才计算 preview，单个预览失败单独提示。
- `useServerProcurement.js` 维护加载、提交中和身份代次，阻止重复提交；切换登录/代理身份后不复用旧业务状态。
- 真实页面移除原型岗位切换和“数据来源：采购后台”提示，刷新为页头常规操作。业务权限使用后端全部有效岗位，前端偏好仅允许切换账套，不再保存选中的演示角色。多岗位账号可直接执行获授权的审批及采购操作，仍须符合指定人员约束。
- 真实进度表默认只带通用预设，不显示原型固定人员或演示年份。加载旧配置时清理仍保持原样的固定人员预设，保留自建及已定制视图；当前预设被移除时回退到有效视图，不改写开发库数据。
- 表单打开时冻结 `expectedVersion` 和来源/合同签名；409 保留输入，要求刷新核对，不自动替换版本重试。权限规则同样保护未保存草稿并处理 409。
- 成功写入后重新读取服务器。若写入已成功而刷新失败，明确提示“服务器已保存；列表刷新失败”，避免再次提交同一操作。BOM 多产品等多请求操作可能部分成功，按已保存部分明确反馈，不声称整体原子。
- 数量、单价按接口四位小数字符串传输；BOM 库存和缺口分配使用整数缩放运算。合同金额由服务端最终校验。
- 新增 `GET access/people`；普通合同 `header` 补齐原型条款与双方联系人字段；个人偏好增加 `configuration.table`，非空时要求 JSON 对象且序列化长度不超过 100000。详见 [后端 API](backend-api.md) 及 [输入字段](backend-api-inputs.json)。没有模型变更和新迁移。

## 开发库准备

## 采购设置联调边界

`/settings/procurement/` 使用 `ProcurementSettingsWorkspace.vue`，通过 `GET/PUT settings/global` 读取和保存公共配置。`settings/business?ledgerId=...` 仍供业务读取，但账套参数不改变配置结果；旧账套设置接口返回 `410 SETTINGS_SCOPE_REMOVED`。页面不把读取失败静默替换为本地默认值；草稿在保存失败和 409 版本冲突时保留，应用管理员与采购主管显示编辑操作，其他岗位显示只读状态。历史原型迁移的本地设置实现不再作为 App 工作区运行。

2026-10-26 实际检查时，开发库账套、物品、岗位规则和采购任务数量均为 0。开发身份 `local_test` 的 Auth `canUseSystemAdmin=true`；此前显示“尚未分配采购业务岗位”是采购授权层漏接系统能力，现已修复。该身份自动获得 `manager`、`purchaser`，进入真实空工作台，无需手动配置岗位，也不会写入岗位规则。

普通业务人员仍按实际组织分配岗位，再按 [显式快照导入说明](snapshot-imports.md) 准备真实账套、供应商、物品、BOM 等目录。导入命令默认预览，只有明确的 `--apply` 才写入；本轮未执行导入或授权。完整业务链路验证使用下述隔离数据库，不把测试数据带入开发库。

## 验证及复现

| 验证 | 结果及范围 |
| --- | --- |
| 前端单元测试 | 98/98 通过，包含演示预设清理、自定义视图保留、全部有效岗位及原型对照回归 |
| 原型浏览器回归 | 37/37 通过，原型数据源由测试显式开启 |
| 真实 Django 联调 | 8/8 通过，临时 SQLite + 真实采购 API，Auth 组织和身份使用隔离测试契约；区分系统白名单与普通应用管理员，覆盖无角色切换时多岗位采购下单 |
| PostgreSQL 后端测试 | 89/89 通过，采购开发容器内独立 `test_` 数据库，测试后销毁；包含白名单/普通管理员/代理边界、组合外键、并发、不可变版本及迁移升级测试 |
| SQLite 后端回归 | 89 项收集，77 通过，12 个 PostgreSQL 专属测试跳过；不代替 PostgreSQL 验收 |
| Django 检查及迁移差异 | `check` 通过，`makemigrations --check --dry-run` 无变化 |
| 前端构建 | 通过；仍存在大于 500 kB 的包体积提示，未在本轮做构建拆分优化 |
| 平台清单检查 | `appctl.py check --skip-secrets` 21 份通过，本检查未验证 Secret 文件 |
| 采购目录差异检查 | `git diff --check -- apps/procurement-management` 通过 |
| 18081 开发容器 | 真实登录、岗位读取、权限页、直达、刷新、历史；1440/1024/390 宽度无整页溢出；连续观察 31 秒无循环重载或页面 JS 错误 |

8 项真实 API 联调覆盖：

1. 浏览器新增需求、刷新恢复、管理审批、指定采购人接收、BOM 生成真实采购草稿。
2. 普通合同保存/生成/提交/审批/下单、跟进、库存参数、个人表格偏好及多行保留；旧版本提交明确 409。
3. 无岗位、接口失败和全部账套只读，历史导航及三种宽度。
4. 浏览器合同预览使用服务器编号，生成后直接保存保留合同版本；另一页面先审批时，原审批表保留意见。
5. 采购需求联系方式及其他定制字段刷新保留；没有采购物料类型的历史内部需求可重新提交。
6. 浏览器岗位保存保留其他岗位及显式排除；版本变化拒绝覆盖并保留当前草稿。
7. 系统白名单无岗位规则时自动进入真实工作台，当前人员的有效岗位与 API 一致，刷新保持可用；普通应用管理员仍按业务岗位授权。
8. 页面不含岗位切换、联调数据来源和固定人员演示预设，前端不能通过偏好切换业务身份；具备管理和采购岗位的指定采购人可直接完成真实下单。

在仓库根目录执行：

```bash
npm --prefix apps/procurement-management/frontend test
npm --prefix apps/procurement-management/frontend run test:browser
PROCUREMENT_TEST_PYTHON="$PWD/.local/venvs/procurement-management/bin/python" npm --prefix apps/procurement-management/frontend run test:integration
npm --prefix apps/procurement-management/frontend run build
npm --prefix apps/procurement-management/frontend run test:live
python3 scripts/appctl.py check --skip-secrets
```

`PROCUREMENT_TEST_PYTHON` 指向已安装采购后端 requirements 的 Python；本轮隔离联调也使用该本地虚拟环境验证。测试专用 `tests/real-api-server.py` 仅监听 loopback，用临时数据库运行真实业务 API，不被正式服务导入，没有修改生产身份校验。

运行中的采购后端管理命令需经过入口脚本读取已挂载 Secret，且关闭入口自动迁移：

```bash
docker exec -e RUN_MIGRATIONS=0 -e RUN_SYNCDB=0 -e COLLECT_STATIC=0 -e WAIT_FOR_DB=0 mj_procurement_management_backend /entrypoint.sh python manage.py check
docker exec -e RUN_MIGRATIONS=0 -e RUN_SYNCDB=0 -e COLLECT_STATIC=0 -e WAIT_FOR_DB=0 mj_procurement_management_backend /entrypoint.sh python manage.py makemigrations --check --dry-run
docker exec -e RUN_MIGRATIONS=0 -e RUN_SYNCDB=0 -e COLLECT_STATIC=0 -e WAIT_FOR_DB=0 -e DJANGO_ALLOWED_HOSTS='*' mj_procurement_management_backend /entrypoint.sh python manage.py test --noinput
```

最后一条只在允许创建和销毁隔离测试数据库的开发 PostgreSQL 上执行。`DJANGO_ALLOWED_HOSTS` 用于兼容已有公共来源测试的测试域名，不修改运行服务配置。

真实开发容器截图由 `test:live` 生成于 `/tmp/procurement-integration-18081.png` 和 `/tmp/procurement-business-permissions-18081.png`。全仓遮罩静态检查仍报告其他 App 的既有问题 `apps/task-management/frontend/src/components/MindMapNode.vue:1332`；采购 App 检查通过，该文件不在本轮修改范围。

## 尚未验证的外部边界

真实开发容器已验证 Auth 系统白名单及空库工作台，普通无岗位身份在隔离联调中验证；完整业务流程也在隔离数据库完成。实际组织的岗位分配、真实基础资料及外部销售、生产、仓储回执仍需按后续业务联调计划验证。本轮不声称财务、排单及跨 App 业务集成已经完成。
