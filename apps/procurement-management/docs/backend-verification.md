# 采购任务后端验证记录

后续更新：2026-10-26 首轮前后端联调及系统白名单修复已完成，PostgreSQL 89/89 测试通过，见 [联调记录](frontend-backend-integration.md)。白名单按 Auth 的 `canUseSystemAdmin` 自动获得采购最高业务权限；普通应用管理员仍与业务岗位分开。下文保留 2026-10-23 后端独立交付时的范围和结果。

日期：2026-10-23。只修改采购 App 的后端、清单及配套文档；现有前端和其他 App 的工作树修改保留。本轮没有部署，没有迁移或写入当前运行中的业务数据库。

## 2026-10-27 产品档案 BOM 接入复核

本轮将采购 BOM 主数据切换为产品档案内部只读接口。采购后端使用 `X-Internal-Service`、`X-Internal-Auth-Secret` 和 `X-Request-Id` 调用产品和 BOM 接口；采购侧只保存 `BomRun`、`BomRunLine` 的历史来源快照。缓存超时允许只读展示过期数据，过期缓存、revision 变化、库存快照变化、产品无 BOM 或本地物料无法按 `materialCode + unit` 匹配时，拆料确认均被阻断。

当前复核结果：

- SQLite 后端 `manage.py check`、`makemigrations --check --dry-run` 通过；`procurement_management_api` 共 143 项测试通过，17 项 PostgreSQL 专属测试按设计跳过。
- 产品档案客户端测试覆盖内部认证头、新鲜缓存、超时使用过期缓存、403 不回退、无效 JSON 和无效业务响应；拆料测试覆盖 revision、缓存状态和库存快照变化冲突。
- 前端 `npm ci`、生产构建、110 项单元测试和 42 项浏览器测试通过。
- `python3 scripts/appctl.py check --skip-secrets` 与 `git diff --check` 通过。
- 本轮未运行隔离 PostgreSQL；PostgreSQL 组合外键、迁移升级和并发约束仍按下方边界执行专项验证。

## 结果

| 检查 | 结果 |
| --- | --- |
| Python 3.11.17 + Django 5.2.18 + DRF 3.18.3 + psycopg 3.3.6 + PostgreSQL 17 | 76 项测试全部通过，包含原有 12 项平台测试 |
| SQLite 开发回归 | 76 项收集，67 项通过，9 项 PostgreSQL 专属测试按设计跳过 |
| Django `check` | 无问题 |
| `makemigrations --check --dry-run` | `No changes detected` |
| `scripts/appctl.py check --skip-secrets` | 21 份清单及运行时模型通过；本检查跳过 Secret 文件 |
| 新增业务模块 Ruff F 类检查 | 通过 |
| 采购目录 `git diff --check` | 通过 |
| DBML 新版语法解析及 PostgreSQL SQL 导出 | 完整基线 77 表、已实现物理模型 46 表，均通过 |

PostgreSQL 使用独立临时容器 `mj-procurement-backend-test-pg`，只绑定 `127.0.0.1:25473`；测试数据库为 `test_procurement_test`。测试后清理该临时容器，不接触现有采购、仓储或 Auth 数据卷。

Python 3.11 验证镜像使用采购 Dockerfile 和新增 DRF 依赖构建，测试时只读挂载当前后端源码，通过独立容器执行 `manage.py test procurement_management_api`；未替换运行服务的 `local` 镜像。

## 覆盖证据

- 原平台：健康、就绪、会话、组织目录、同源写入保护、管理员引导与配置版本兼容。
- 需求：创建即建立来源、任务、来源数量和待审批轮次；退回说明、来源修改重提、完整分工、签名、指定接收人、备注采购需求、事务中途失败回滚、金额上限与定制要求投影。
- BOM：产品档案产品编码匹配、树形节点和累计数量、缺失 BOM/本地物料阻断、产品档案客户端认证与缓存回退、revision/库存签名冲突、重复计算及分流复用、处理方式切换保留历史、已提交单据保护及整体回滚、占用和跨账套调拨只生成计划。
- 合同：逐行金额单次舍入、相同内容生成幂等、修改清除生成版本、保留历史合同及审批、指定人员分离、管理员不能冒用指定审批人或采购人、买方主体由账套 Auth 引用确定。
- 采购及仓库：多任务分配上限、跨单需求占用、仓库数量禁止普通编辑、延期原因、退货异常额度、撤销释放、完成保留额度、寄出禁止撤销、非退款关闭等待新的合格仓库事实。
- 库存和生产：库存不重复扣待检、备库确认幂等、生产草稿车间为空、生产完成与仓库入库分别导入、采购到货不冒充完整任务交付。
- 授权：独立岗位、部门及下级、排除优先、普通应用管理员无自动业务权、销售本人来源、经办本人任务、财务交付范围、跨任务采购整单隔离、代理生效用户及实际操作者审计、统一列表/详情/统计/导出/附件范围。
- 附件和个人配置：越权拒绝、写文件后事务失败清理、来源附件变化使审批失效、个人视图所有权及版本化删除、原型预设配置读取。
- 快照：默认预览整体回滚、显式 `--apply`、同版本幂等及异内容冲突、旧版本不覆盖、产品档案 BOM 不进入采购快照导入、销售来源升级、已接收来源拒绝覆盖、整批失败回滚、Auth 主体名称权威快照。

9 项 PostgreSQL 专属验证：

1. 同账套组合外键拒绝跨账套引用。
2. 任务产品/来源三元关系及数量 CHECK 约束。
3. 合同内容的数据库不可变保护。
4. 同一接单并发审批仅一个成功。
5. 不同采购单并发分配不能超占同一任务。
6. 同一来源并发退货不能超过异常额度。
7. 快照并发重放和旧版本乱序。
8. `0001 → 0002 → 0003` 升级保留原两张平台权限表及既有行。
9. 来源修改与接单审批并发，最终不能遗留有效旧审批。

## 复现

本地虚拟环境的快速回归：

```bash
.local/venvs/procurement-management/bin/python apps/procurement-management/backend/manage.py check
.local/venvs/procurement-management/bin/python apps/procurement-management/backend/manage.py test procurement_management_api --noinput
.local/venvs/procurement-management/bin/python apps/procurement-management/backend/manage.py makemigrations --check --dry-run
python3 scripts/appctl.py check --skip-secrets
```

使用单独 PostgreSQL 测试实例时显式设置测试环境，不能指向业务库：

```bash
DB_ENGINE=postgres \
DB_HOST=127.0.0.1 DB_PORT=25473 \
DB_USER=procurement_test DB_NAME=procurement_test \
.local/venvs/procurement-management/bin/python \
apps/procurement-management/backend/manage.py test procurement_management_api --noinput
```

## 本轮未验证或未执行的边界

Auth 组织与主体的业务测试使用契约 Mock，未修改真实用户、岗位或组织配置。外部销售、生产和仓储 API 未联调，只验证显式导入及采购侧快照口径；产品档案 BOM 内部只读接口已完成采购后端客户端和前端工作台接入。当前运行服务未执行新迁移或导入；隔离 PostgreSQL 的迁移升级、组合外键和并发约束仍需专项执行。
