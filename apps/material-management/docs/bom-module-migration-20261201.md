# BOM 模块迁移（已正式切换）

2026-12-01 已完成正式切换，最终状态与生产核验见 [正式发布记录](bom-module-release-20261201.md)。以下实现、演练与操作说明保留迁移前的历史记录。

用户当前目标：将产品档案内的 BOM 管理整体移入物料管理独立系统，保留原页面和业务规则，独立数据库承接历史数据；切换后旧 BOM 管理入口下线。此前“复制两份后各自维护”的设计已废止。本轮只实现、演练和构建，未部署、未导入生产库、未冻结生产 BOM。

## 实现范围

- 产品 BOM、物料档案、物料组合直接迁移原 Vue 页面及相关筛选、树、导入预览、详情、组合编辑、权限和分组面板，API 改为 `/api/material-management/`。沿用平台外壳、登录、代理身份、审计和桌面使用提示。
- 后端 BOM 业务规则迁入 `material_management_api/bom/`。新的 `mm_bom_*` 表位于物料管理自己的 PostgreSQL，保留源物料、BOM、节点、分组、组合和历史记录编号、时间、Decimal 数量、扩展字段、删除状态、确认状态与权限配置。
- 产品仍由产品档案维护。新系统通过 `/api/product-archive/bom-product-references/` 读取当前用户有权查看的产品及字段，不直接连接源数据库，不在接口失败时回退到无权限过滤的快照。该接口不读取 BOM，避免切换后的循环调用。
- 迁移前检查已有简化版物料库是否发生业务修改；若发现新增、删除或 revision 改变，拒绝继续，要求对账。迁入后旧 UUID 目录接口返回 410，不再维护第二套物料。
- 源系统使用 `bom-module-owner` 状态：1 原系统；2 冻结写入；3 新系统接管。冻结与原写入锁定同一行，等待在途写入完成；过期确认的延迟更新也遵守冻结。
- 新库导入后为核验状态，禁止业务写入。`activate_bom_module` 再次逐字段核对最终快照后开放新写入。源系统核验新库摘要、本次冻结时间及开放状态后才切换。
- 切换后产品档案隐藏原 BOM 导航及 BOM 设置，产品相关 BOM 展示从新库获取；原 BOM API 转发调用者真实身份至新系统，内部物料/BOM接口继续提供原编号和只读结构。旧表保留用于审计和回滚，不执行删表。

为迁移后能完整使用，修复了原逻辑带入的问题：树行编辑修改了显示副本、分组保存重建编号导致组合关联丢失、旧节点扩展字段在编辑时丢失、接口错误提示遗漏、抽屉焦点与离开保护。组合及关联产品内的 BOM 面板保留原内容；产品主档的其他业务仍在产品档案维护。

后续故障复核修复：新产品目录返回错误修订号、目录读取导致 BOM 草稿误冲突、新产品直接打开失败、PostgreSQL 组合修改/删除的外连接行锁错误、旧过期读取覆盖新确认、组合超过 200 条时静默截断、导出文件名/元数据使用未过滤的旧产品字段、核验期权限 GET 意外创建记录。前端修复组合失败自动换修订号重发、删除失败关闭确认框、权限目录延迟加载、关联抽屉过期响应覆盖、窄桌面物料名称列塌陷及历史未分组组合不可见。回归与边界见验证记录。

## 已完成的隔离演练

备份实际路径：`/data/disk1/backups/mj_program_platform/apps/material-management/bom-split-20261201/`。写入前确认设备 `/dev/sda`、XFS、UUID `b6a8a116-d267-4755-b300-758729d7750b`。

源快照以只读 REPEATABLE READ 事务导出，摘要：

`e05a4c0772bb6622d6adb1cff8f0ab6c76f15b32fb3405b99f0586a7546c7a2c`

| 集合 | 数量 |
| --- | ---: |
| 产品引用 | 1,086 |
| 物料 | 31,716 |
| BOM | 64 |
| BOM 节点 | 7,719 |
| 分组 | 1 |
| 权限配置 | 1 |
| 组合 / 组合明细 | 0 / 0 |
| 历史记录 | 233 |

先演练 SQLite，再将当前物料管理 PostgreSQL 只读备份恢复到无网络的隔离 PostgreSQL 容器，运行 0007、导入和 `verify_bom_module`。核验覆盖所有字段，包括主键、外键、Decimal 和微秒时间；数据全部一致。原简化库 31,716 条物料、64 份 BOM、7,719 个节点没有导入后的业务修订，旧表未被覆盖。生产服务和数据库均未修改。

证据：`pg-legacy-migration.log`、`pg-import.log`、`pg-verify.log`、`legacy-material-management.dump`、`source-snapshot.json`。这些文件仅存在备份盘，不进入源码交付。演练快照不含正式冻结凭证，不能用于正式激活。

验证记录及截图在 [verification/bom-migration](verification/bom-migration/)；详细结果见同目录 `results.md`。

## 预览与构建

统一预览入口：<https://oa.hzmaijie.com:4433/__preview/start?app=material-management>。保留原登录与预览资格检查。本轮仅检查了未登录请求返回 401，未使用真实账号写入。浏览器交互验证使用自动化测试隔离接口，不接入用户预览。

配套后端与迁移尚未正式上线，统一预览目前不能完成新 API 的真实业务操作。代码没有模拟成功或假数据回退；后端上线后同一预览入口直接工作。

两端前端均使用 `python3 scripts/frontend-release.py build --app <app-id> --env-file server.env.docker` 完成候选构建。没有替换正式前端、重建生产容器或自动发布。产品档案存在用户其他未发布修改，正式发布前必须按本次文件差异组装隔离源码，不将无关工作一并部署。

## 正式切换步骤（需用户确认部署后执行）

先按平台发布流程备份两端数据库、源码和当前镜像到新盘，确认挂载，检查生产配置与依赖。部署仅包含本次变更的两端后端；源系统初始状态仍为 1。安排短暂 BOM 维护窗口，停止正在进行的物料分页同步任务。

以下命令中的 `<最终快照>` 是新盘下未使用过的文件名，`<SHA256>` 使用导出命令实际输出，不能复用上面的演练摘要。

```bash
docker exec mj_product_archive_backend python manage.py bom_module_cutover freeze
python3 apps/material-management/tools/export_bom_snapshot.py <最终快照> --require-frozen

docker exec -i mj_material_management_backend python manage.py import_bom_module /dev/stdin --sha256 <SHA256> < <最终快照>
docker exec -i mj_material_management_backend python manage.py import_bom_module /dev/stdin --sha256 <SHA256> --apply < <最终快照>
docker exec -i mj_material_management_backend python manage.py verify_bom_module /dev/stdin --sha256 <SHA256> < <最终快照>
docker exec -i mj_material_management_backend python manage.py activate_bom_module /dev/stdin --sha256 <SHA256> < <最终快照>
docker exec mj_product_archive_backend python manage.py bom_module_cutover activate --sha256 <SHA256>
```

随后按显式 `server.env.docker` 配置构建、发布已确认的两端前端，验证健康、登录、真实权限、物料/BOM数量、代表性结构与导出、旧入口隐藏、内部采购/仓库调用和审计。刷新旧浏览器会话。物料分页游标由各 App 自己签名，切换前生成的未完成游标不能跨库使用；重新启动该批次即可，保留已完成的增量水位，物料编号和更新时间不变。

`export_bom_snapshot.py` 在宿主机验证备份盘，源容器只执行只读导出，凭据留在容器内。导出文件拒绝覆盖。导入原子执行，字段或关联验证失败会整体回滚；同一摘要重复导入返回 alreadyImported，其他摘要拒绝覆盖。

## 回退边界

新库尚未开放写入时，用 `bom_module_cutover cancel-freeze` 恢复旧写入。该命令先通过受服务身份保护的 `POST /api/internal/material-catalog/revoke-freeze/` 持久撤销本次冻结凭证，收到匹配凭证的成功响应才解除源冻结；请求失败则继续冻结。撤销与新库激活锁定同一个目标库写入状态行：激活先完成则拒绝撤销，撤销先完成则禁止激活该冻结的旧快照（即使快照之后才导入）。真实 PostgreSQL 并发回归已覆盖这一边界。

撤销后修复或从备份恢复隔离目标，再重新冻结、重新导出并迁移，不能复用已撤销的快照；目标已有迁移凭证时导入工具仍禁止覆盖。新库已激活后，取消冻结和自动回退旧数据均被拒绝，须保全新库增量再制定回退或前进修复方案。不得直接切回旧表丢弃新数据。

`tools/extract_bom.py` 与 `tools/extract_frontend.mjs` 只保留一次性提取来源记录，手工审查后的实现已经调整，不能重新运行覆盖现有实现。历史发布文档中的“直接部署”授权已被当前“先预览、确认后发布”要求替代。
