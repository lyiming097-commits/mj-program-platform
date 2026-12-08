# 供应商往来页头操作栏

2026-11-19，仅更新统一前端预览，尚未正式发布。桌面列表卡片内的页头独立一行右对齐显示“刷新 / 导出 / 新增供应商”，沿用平台按钮、权限提示、弹窗及未保存保护，手机保持原布局。

## 实现行为

- 新增供应商：填写编码、名称、合作状态，可选联系人、电话、税号及地址。建立跨账套共享供应商主档和合作档案，不创建供货关系或业务单据。保存后刷新列表并打开新供应商详情。主列表按物料展示，没有供货关系的新供应商不会凭空增加物料行。
- 导出：按当前物料主列表筛选导出全部结果，CSV 不受当前分页限制，保留无供应商物料、零参考价、供货类型及启停状态，使用既有 CSV 公式安全处理。
- 刷新：复用现有列表读取链路，只产生一次列表请求，不加载全部业务资源。

原供应商目录只读，原导入服务并非手工新增接口，因此补充最小配套端点：`GET/POST /api/procurement-management/supplier-relations/suppliers` 和 `GET /api/procurement-management/supplier-relations/materials/export`。GET 供应商端点只读取公共设置的启用合作状态，POST 复用已有供货关系命令幂等服务、事务及审计；不新增表或迁移。重复编码、名称及非空税号返回 409，不覆盖已有资料。三个业务角色沿用现有业务权限，代理审计同时记录实际与有效身份，重试仍重新校验权限。

新增 `features.supplierDirectoryActions` 能力标识。预览连接旧生产 API 时，新增和导出可见但禁用，并提供配套更新原因；刷新继续可用。完整新增和导出使用隔离 API 验证，不在生产创建模拟供应商。

## 验证结果

| 检查 | 结果 |
| --- | --- |
| 隔离 PostgreSQL：新增供应商及物料目录 | 21 项通过，覆盖三级角色、撤权、代理审计、同命令重试、身份资料冲突、无效合作状态、完整筛选导出及 CSV 安全 |
| 采购前端单元 | 389 项通过，包含全部禁用控件原因提示检查 |
| 物料供应商浏览器回归 | 13 项通过，包含刷新请求数、筛选导出、失败留稿与幂等重试、未保存确认、保存后详情、旧后端保护 |
| 桌面及手机 | 1440、1024、768px 桌面三个按钮同行、操作栏位于列表上方、页面无横向溢出；390px 手机无新增操作栏，原列表及详情保留 |
| 后端检查 | Django check 无问题；makemigrations --check --dry-run 无遗漏迁移 |
| 构建 | 统一 frontend-release 入口，显式 server.env.docker，隔离源码构建成功；既有大分包提示保留 |
| 统一预览 | 用户级 frontend-preview 服务 active；本地 22007 模块返回最新操作栏；公网未登录访问返回 401，原预览鉴权保留 |

构建命令：

```bash
python3 scripts/frontend-release.py build --app procurement-management \
  --env-file server.env.docker \
  --source-root /usr/local/mj_program_platform/backups/apps/procurement-management/supplier-header-actions-20261119-092323/candidate
```

备份与日志位于 `backups/apps/procurement-management/supplier-header-actions-20261119-092323/`，写入前已核实 `/dev/sda` XFS，UUID `b6a8a116-d267-4755-b300-758729d7750b`。其中 `source-before.tgz` 为修改前源码，`source-after.tgz` 及 `source-after.sha256.json` 为本次交付快照；`backend-test-1795051855563955878.log`、`frontend-unit-final.log`、`browser.log`、`build.log` 保存结果，`screenshots/` 保存桌面、手机及新增表单截图。

## 交付边界与后续

已实现操作栏及配套业务能力，没有新增需延期的技术债务，也没有临时权限或数据完整性妥协。预览旧 API 的禁用提示是配套发布保护。

P1 待用户确认[统一前端预览](https://oa.hzmaijie.com:4433/__preview/start?app=procurement-management)后，按仓库流程统一发布采购全部待发布改动并完成上线验证。本次没有正式切换前端、后端或 worker，没有执行生产迁移，没有写入生产业务数据。发布时需包含本次配套后端，否则新增和导出保持禁用。其余未发布源码和既有技术债务保持原状态。


## 卡片内右对齐调整

按后续要求，页头按钮通过列表卡片的具名插槽放入原卡片内，并沿用 flex 工具栏右对齐；三个按钮保持同行。新增、导出、刷新及权限逻辑沿用既有实现，无后端变化、无新增技术债务或临时妥协。

本轮定向浏览器 3 项通过，覆盖 1440、1024、768px 的卡片内归属和右边缘对齐、刷新单次请求、导出及新增供应商原交互、旧后端能力保护和 390px 手机原布局；其余 10 项未重跑。禁用原因检查及显式 server.env.docker 的隔离源码构建通过。证据与本轮改前备份位于 `backups/apps/procurement-management/supplier-actions-in-card-20261119-014247/`。已更新统一预览，尚未正式发布；配套发布仍为 P1 后续步骤。


按钮顺序按后续要求调整为从左到右“刷新、导出、新增供应商”，保持卡片内右对齐。仅调整模板顺序，同步既有浏览器顺序断言，无新技术债务；统一预览已更新，尚未正式发布。

本轮按钮排序的既有定向浏览器检查通过（1 项，其他 12 项按范围跳过），覆盖三个桌面宽度、卡片内右对齐、刷新与导出及手机回归；显式生产配置隔离构建通过。证据：`backups/apps/procurement-management/supplier-actions-order-20261119/`。
