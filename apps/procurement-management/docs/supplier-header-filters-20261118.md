# 供应商往来所有数据列表头筛选（2026-11-18）

## 实现范围

桌面供应商往来主列表的 11 个数据列均可在表头筛选。物料编码、名称、规格型号、单位、供应商使用独立文本条件；供应商家数、含税参考价使用数值范围；价格日期使用日期范围；物料状态、供货类型、供货状态使用状态选项。规格型号同时匹配正式物料的型号与规格，待关联项匹配其来源型号。物料状态覆盖正式启用、正式停用、待关联，并兼容旧 `linked` 已关联深链。

供应商详情“供货关系”的共享参考价、价格日期、备注列同时补齐筛选，其他数据列保留原筛选。“操作”列是查看/编辑按钮，不作为数据筛选条件。采购订单、往来流水和商务约定沿用原有筛选。手机沿用既有控件与布局。

筛选在后端完整结果上执行后再分页，不在当前页做截断筛选。物料仍按组分页、不拆供货明细；家数按所有已应用关系条件的供应商 ID 去重，同一供应商的两种供货类型只计一家。数量范围支持 `0`，金额上下界沿用十进制四位精度，日期上下界含当天。指定金额或日期范围时无值关系不匹配，未限定时继续展示未维护、待确认和零供应商物料。供应商、价格、日期、类型、启停等组合条件必须命中同一条供货关系。

筛选条件以平面参数写入 URL；修改条件重置当前列表页码，支持刷新与前进后退恢复，清空操作一次移除对应列表全部条件。旧 `material_q` 综合搜索仍有效，桌面编辑编码列时改用独立编码条件并清除旧综合搜索。保留请求取消、身份切换及过期响应保护，修正快速筛选后立即清空时可能复用已清空缓存的情况。

## 接口契约

只扩展已有只读接口，不变更写入接口、模型或迁移：

| 接口 | 新增参数 |
| --- | --- |
| `GET supplier-relations/materials` | `itemCode`、`itemName`、`model`、`unit`、`supplierCountMin`、`supplierCountMax`、参考价及日期范围；`association` 新增 `active` / `inactive`，保留 `linked` / `pending` |
| `GET supplier-relations/supplies` | `note`、参考价及日期范围 |
| 两个接口共用 | `referencePriceMin`、`referencePriceMax`、`referencePriceDateFrom`、`referencePriceDateTo` |

空条件不发送；负数/非整数家数、负数/超四位小数金额、无效日期和倒置范围返回 `400`。输入字段见 `backend-api-inputs.json` 的 `MaterialQuery`、`SupplyQuery`。范围校验共用现有业务读取权限，不增加授权。

启动和 `access/me` 返回 `features.supplierRelationHeaderFilters=true`。统一预览连接旧生产 API 时禁用新增控件、保留原筛选，并明确提示需配套后端；若直接打开带新条件的深链，阻止不支持的请求，允许清空恢复浏览，不能静默忽略条件或展示未筛选结果。

物料主列表没有独立导出入口。本次不新增导出；供应商详情“导出供应商往来”继续按原供应商及往来日期导出，不将供货参考价筛选混入财务往来导出。

## 验证与交付

使用新建独立 PostgreSQL 17.4（仅绑定本机 `55447`）和浏览器隔离 API，未写入生产业务数据。测试覆盖正式/待关联、空供货、去重家数、金额零值及精度、日期边界、同一关系组合条件、分页前筛选、权限/代理/撤权、URL 恢复、清空、旧后端保护和桌面/手机。

验证日志和截图位于 `backups/apps/procurement-management/supplier-header-filters-20261118/`，修改前源码保存在 `before/`。写入前已核实 `backups` 使用 `/dev/sda` XFS，UUID `b6a8a116-d267-4755-b300-758729d7750b`。最终结果如下。

先交付[统一前端预览](https://oa.hzmaijie.com:4433/__preview/start?app=procurement-management)，待用户确认后，按应用流程统一发布全部待发布改动并完成配套后端核验。本次不切换正式镜像、不迁移或导入生产数据；无新增技术债务或临时权限放宽。


| 检查 | 结果 | 证据 |
| --- | --- | --- |
| 独立 PostgreSQL 后端回归 | 41 项通过，覆盖物料目录、供货关系、共享授权及 PostgreSQL 约束 | `backend-final-tests.log` |
| 前端单元 | 383 项通过 | `frontend-tests.log` |
| 浏览器 | 14 项通过，无跳过；桌面 1440/1024/768、手机 390，全部模拟写入拦截在隔离 API | `browser-final-tests.log` |
| 显式生产配置构建 | `frontend-release.py build --app procurement-management --env-file server.env.docker --source-root /usr/local/mj_program_platform` 通过，仅注入公开 `VITE_API_BASE_URL` | `production-final-build.log` |
| Django 检查及模型一致性 | 系统检查无问题，`makemigrations --check --dry-run` 无变更 | `backend-checks.log` |
| 查询量 | 默认目录 10/579/1,000 个物料均固定 3 条 SQL；家数与价格组合筛选同为 3 条 SQL | 后端定向用例 |
| 统一预览 | `/__preview/health` 返回 `ok:true` 且采购应用在 `runningApps` 中；外部预览入口未登录返回 401，保留正式登录校验 | `preview-health.json` |

截图保存在同目录 `evidence/`：`materials-1440.png` 为所有列默认表头，`all-header-filters-1440.png`、`all-header-filters-1024.png`、`all-header-filters-768.png` 用于控件布局与 URL 状态，`header-filters-mobile-regression.png` 用于手机回归。浏览器响应是隔离夹具，用于界面、请求参数和竞态验收，实际数据库筛选结果另由 PostgreSQL 用例独立核对，不将夹具截图作为生产数据或筛选结果证据。

构建保留既有大于 500kB 的分块提示；本次未调整范围外分包。最初新增浏览器用例使用了过期日历定位器及加载过程中的占位表格，已改为当前组件契约并完整重跑；最初 SQL 统计断言误用了表名片段，已改为直接核对实际查询总数。原始失败日志和最终通过日志均保留，未计为通过。

尚未完成工作：用户预览确认后的统一正式发布与上线核验（P1）。本次无新增技术债务或业务正确性妥协；预览阶段使用能力检查兼容旧后端，正式发布需前后端配套。独立测试数据库数据保留在本批备份的 `pgdata/`，测试后停止其容器。
