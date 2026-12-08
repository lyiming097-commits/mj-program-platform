# 采购审批请求超时修复（2026-11-20）

发布状态：已于 2026-11-20 17:37:52（北京时间）随 `all-pending-20261120-092306` 正式上线，原实施过程保留，最终验证与边界见[正式发布记录](deployment-all-pending-20261120-092306.md)。

状态：代码和隔离验证完成，统一前端预览已更新；尚未正式发布，无生产业务数据变更。

## 原因与处理

原入口 `WorkspaceHeader → ProcurementWorkspace.openInbox → ensureFullData → gateway.loadFull` 在显示审批列表前等待全部采购、生产、BOM、物料等目录。线上 07:35、07:36 UTC 的 `production-tasks?page=1&pageSize=100` 超过浏览器 15 秒上限，网关记录 499；审批提交接口本身正常。60 张生产草稿逐单重复读取相同 BOM、领料和合同覆盖数据，进一步拖慢了这个前置请求。完整物料目录还有 323 页、约 17 MB，不应作为审批列表的前置依赖。

本轮处理如下：

- 新增只读 `GET /api/procurement-management/purchases/approvals`，复用业务身份、岗位和 `visible_purchases` 范围；查询真实 `pending` 状态，按采购明细分页，直接投影列表所需字段，不组装采购详情，不访问生产、BOM、仓储，也不写业务或缓存。
- 支持 `page`、`pageSize`、具体 UUID `ledgerId`，以及 JSON `filters` 中的内容、状态、相关人员、时间范围；总账套省略 `ledgerId`。候选来自完整账套范围，稳定排序，审批后失效页码夹取到末页。
- 打开采购审批及其深链时不再执行 `ensureFullData`，独立加载分页列表；复用原详情入口、抽屉、表头筛选和紧凑分页。URL 使用 `approvalPage`、`approvalPageSize`、`approvalFilters`，筛选回首页，支持刷新恢复；隔离旧请求及卸载后的响应，失败可重试，刷新期间保留已有结果。
- 分页固定在审批抽屉可视区域，列表内部纵横滚动，不推动分页；只限定采购审批，不调整接单审批和消息的现有逻辑。
- `ProductionView.get()` 增加仅在单个 GET 内生效的读取复用：同一产品/拆分的已确认 BOM、BOM 行、活动领料、合同分配、覆盖预算及相关映射批量读取。避免反复解析大 BOM JSON；映射只读本 run 涉及的物料。可变覆盖池返回副本，请求结束释放，写命令仍实时重新核验。
- bootstrap 声明 `purchaseApprovalInbox` 能力。旧后端未声明该能力时，前端兼容分支仅读取采购目录和人员并筛选分页，不再调用其他全集。新能力已声明后的 401/403/404/500 均显示原错误，不自动回退或放宽权限。

API 请求及现有响应保持兼容，无模型修改或数据库迁移，不清理历史表、不增加权限、不更改 Auth、门户或仓储服务。浏览器 15 秒上限保持原值。

## 同数据只读性能对比

在同一个 PostgreSQL `REPEATABLE READ READ ONLY` 事务中，对生产列表原实现与候选实现进行比较。候选模块仅注入独立维护进程的内存，没有替换线上文件或重启服务。

| 指标 | 原实现 | 候选实现 |
| --- | --- | --- |
| 返回生产记录 | 60 | 60 |
| 总耗时 | 16.341 秒 | 2.886 秒 |
| SQL 数量 | 1,535 | 104 |
| 数据库耗时 | 5.934 秒 | 0.286 秒 |

两份响应 SHA256 均为 `1c1555d5a1f7c940249c2d18ce887aee526b761545498ee7d7903b86b6e0fc03`，内容一致。此结果属于同数据只读比较，不代表修复已经在正式流量生效，也不是新审批分页 API 的耗时。

证据：[最终性能结果](evidence/approval-timeout-fix/performance-final.json)。中间版本 `performance.json` 保留用于追踪，不作为最终指标。

## 最终验证

| 验证 | 结果及证据 |
| --- | --- |
| 隔离 PostgreSQL 后端 | 56/56，通过审批列表、实际合同提交/审批、岗位/代理/匿名/无岗位、查询数边界、日期和参数、跨页无重复，以及生产覆盖、事务、领料门禁和请求内复用回归；`backend-complete.log` |
| 前端单元 | 408/408，通过新能力请求、旧能力兼容及错误不回退；`unit-final.log` |
| 真实隔离 API 浏览器 | 1/1，通过创建、合同生成、提交、查看、审批、徽标更新及账套切换；打开审批只请求新列表，不读业务全集；`browser-count-final.log` |
| 列表浏览器 | 3/3，通过 45 行分页、跨页筛选、深链刷新、503 重试、延迟旧账套响应隔离，以及不声明新能力时读取真实待审批采购单；`browser-ui-final.log` |
| 桌面布局 | 768、1024、1440 px，无页面横向溢出；分页位于可视区域，表格纵横滚动不移动分页；见下方截图 |
| Django 与迁移 | `check` 无问题，`makemigrations --check --dry-run` 为 `No changes detected`；`django-check.log`、`migrations-check.log` |
| 生产配置隔离构建 | 显式 `server.env.docker` 构建通过；保留已有大分块提示；`build-final.log` |
| 统一预览 | 公共 health 正常，采购 Vite 的四个相关模块均 HTTP 200，修复标记存在；[模块核验](evidence/approval-timeout-fix/preview-modules.json) |

截图：[768 px](evidence/approval-timeout-fix/inbox-768.png)、[1024 px](evidence/approval-timeout-fix/inbox-1024.png)、[1440 px](evidence/approval-timeout-fix/inbox-1440.png)。上述日志位于同一 `docs/evidence/approval-timeout-fix/` 目录。

浏览器业务写入全部使用独立 PostgreSQL、临时媒体和测试身份中间件；没有在生产伪造身份或创建测试单据。新增列表布局测试使用只读响应 mock，真实审批及旧后端兼容场景使用隔离 API。初次验证发现 `pending` 状态、URL `search` 同名函数及不可输入的内容筛选控件问题，均已修正，最终真实链路与布局复验通过；中间失败日志保留，没有放宽权限、超时或正确性断言。

## 产物与交付边界

已核实 `backups/` 为 `/dev/sda` XFS，UUID `b6a8a116-d267-4755-b300-758729d7750b`。隔离源码及构建位于 `backups/apps/procurement-management/approval-timeout-fix-20261120/`；没有复制生产 Secret 到前端。19 个本轮运行代码/测试文件的校验值见[源码清单](evidence/approval-timeout-fix/source-manifest.json)。其他会话修改保留，不能据此清单将整个采购 App 的差异归为本任务。

收尾时其他会话为 `ProcurementWorkspace.vue` 增加了 `useFilterCandidateIdentity` 并替换原筛选目录身份计算，未改本轮审批入口、URL 传参或独立读取逻辑；该后续修改保留，未覆盖到已验证候选。上述测试和构建针对已冻结版本，不代表其他会话后续代码已经一并验证；统一热预览会读取当前工作树。[冻结核验与后续工作树差异](evidence/approval-timeout-fix/workspace-followup.json)留档，正式发布前须重新冻结并验证完整范围。

构建命令：

```bash
python3 scripts/frontend-release.py build --app procurement-management \
  --env-file server.env.docker \
  --source-root backups/apps/procurement-management/approval-timeout-fix-20261120/source \
  --out-dir backups/apps/procurement-management/approval-timeout-fix-20261120/dist
```

统一预览：[进入采购管理预览](https://oa.hzmaijie.com:4433/__preview/start?app=procurement-management)。预览继续使用正式登录、授权、API 和审计；正式后端尚未具有新能力，因此当前预览使用兼容路径。已验证兼容场景，但没有使用真实账号执行生产审批写入验收。

尚未完成：用户预览确认后的采购 App 全部待发布变更重新冻结、必要备份、前后端及使用同镜像的 worker 配套发布和正式请求链路核验。本轮没有进行部署、生产迁移、历史清理或线上服务重启。

临时兼容方案及风险：旧后端兼容分支仍读取完整采购目录，只用于前后端分阶段交付；采购单积累后仍有扩大量级的成本。新后端上线后自动使用服务端分页，建议稳定后移除兼容分支，按 P2 记录为 `PM-APPROVAL-001`。无新增授权或数据完整性妥协；现有测试、界面和历史清理债务保留。
