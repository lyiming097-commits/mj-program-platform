# 物料分级管理验收

验收日期：2026-11-03。范围限定仓储 App；真实 Gateway、Auth、PostgreSQL 和共享平台控件继续使用。开发库已执行增量迁移与分类导入，未提交代码或生产部署。

操作和接口见 [物料分级管理](material-categories.md)。本轮明确将物料分类与产品组成目录分开维护；全局共享物料、公司库存独立、管理员维护规则不变。

## 本地迁移与导入

迁移前备份保存在 `.runtime/material-categories-20261103-RpY0Hf/before.dump`，已通过 `pg_restore --list` 检查，并恢复到隔离审计库 `warehouse_prototype_audit_categories_20261103` 用于原记录对照。备份、完整逐行预览和运行报告保留在本地 `.runtime`，不作为应用代码打包。

| 检查 | 实际结果／证据 |
| --- | --- |
| 迁移前关系与余额／流水 | [关系错误 0，余额错误 0](evidence/material-categories/2026-11-03/before-audit.json) |
| 增量迁移 | `warehouse_master_data.0006` 新建分类表、可空分类关联及创建幂等字段；未重置迁移链 |
| Excel 内容 | 文件 SHA256 `7548a338256da2a3844c8a2fda29f40a4bae17e2b00b8c552bc590df8c9bb93a`；[导入摘要](evidence/material-categories/2026-11-03/import-summary.json) |
| 实际导入 | 创建 152 条分类；32,284 条末级资料没有导入；原物料总数 2,825 保持 |
| 已有档案归类 | 66 条精确物料编码匹配、177 条唯一完整路径匹配，共 243 条；2,582 条待归类，保留旧分类文字 |
| 编号预留 | 包含未导入 Excel 叶项；`1.1.01` 已预留至 9999，下一号为 10000；不回收已有编号 |
| 特殊行 | 67 条空全名按编码关系识别；非标准编码 `9.1.12.0012（禁用）`（Excel 第 25132 行）仅报告，未改写 |
| 原记录核对 | [迁移及导入后历史字段差异 0](evidence/material-categories/2026-11-03/migration-history.json)，原物料、来源绑定、默认仓库、业务与配置记录保持 |
| 迁移后审计 | [关系与余额错误均为 0](evidence/material-categories/2026-11-03/migration-audit.json) |
| 验收写入后核对 | [原记录字段差异仍为 0](evidence/material-categories/2026-11-03/delivery-history.json)，[交付关系与余额错误均为 0](evidence/material-categories/2026-11-03/delivery-audit.json) |

迁移前开发库实际没有库存余额或流水，因此开发库摘要只能证明空库存未被意外写入。独立 PostgreSQL 真实增量迁移测试另建非零库存 `5.000001`、锁定量 `1.000001`、成本 `3.2500` 及真实关联流水，逐字段核对迁移前后完全一致；未以空库检查代替非零库存验证。

浏览器回归仅追加带 `warehouse-acceptance`、`AC` 编码标记的本地验收公司、分类、物料及业务记录，保留现有资料；这些额外记录不包含在 Excel 导入统计中。验收会话原公司偏好在回归后恢复。

## 自动化结果

| 验证 | 实际结果／证据 |
| --- | --- |
| 独立 PostgreSQL 全量 | [461/461 通过](evidence/material-categories/2026-11-03/backend-tests.txt)，独立数据库 `test_warehouse_categories_release`，结束后销毁测试库 |
| 最后分类及真实迁移复验 | [14/14 通过](evidence/material-categories/2026-11-03/backend-category-migration-tests.txt)，含非法 ID、并发编号、采购竞争、幂等重试及非零库存迁移 |
| 前端测试 | [347/347 通过](evidence/material-categories/2026-11-03/frontend-tests.txt) |
| 前端构建 | [通过](evidence/material-categories/2026-11-03/frontend-build.txt)；保留既有 SheetJS 约 500 kB 分块体积提示 |
| Django 与迁移状态 | [系统检查通过](evidence/material-categories/2026-11-03/django-check.txt)，[无遗漏迁移](evidence/material-categories/2026-11-03/migration-check.txt) |
| DBML | [覆盖 63 张仓储表、全部具体字段和公司约束](evidence/material-categories/2026-11-03/dbml-check.txt) |
| 平台检查 | [`appctl.py check --skip-secrets` 通过](evidence/material-categories/2026-11-03/appctl-check.txt)，验证 21 个 App manifest |
| 浏览器相关整轮 | [16/16 通过](evidence/material-categories/2026-11-03/browser-tests.txt)，五个套件、两个桌面尺寸，固定源码快照与结束时指纹一致；[运行状态](evidence/material-categories/2026-11-03/browser-status.json) |
| 仓储差异检查 | [`git diff --check -- apps/warehouse-management` 通过](evidence/material-categories/2026-11-03/diff-check.txt) |

后端覆盖动态深度、任意层挂料、直属／后代过滤、重名、停用祖先、引用删除、不可修改结构、版本冲突和普通用户只读；自动编号覆盖前导零、四位扩五位、Excel 预留、失败回滚、真实采购建档竞争和同键并发。导入覆盖预览零写入、摘要失效、重复执行、唯一／歧义匹配、空全名和非标准编码，分类变化不改库存和流水。

## 浏览器入口与证据

| 原型／页面入口与条件 | 实际结果 | 测试证据 |
| --- | --- | --- |
| 设置 → 物料档案 → 分类树，管理员 | 新增根／子分类，继承编码前缀；排序、停用、恢复生效；停用时新增子分类禁用，原因可查 | `material-categories.spec.js` 两尺寸；分类树截图 |
| 分类树选父节点 → 新增物料 | 自动预选分类，不填写编码，保存生成编号；物料可直属父节点 | 同套件真实 POST 及返回档案核对 |
| 分类树父／子查询 | 父类包含直属及后代；22 条物料从 20 条分页切换到第 2 页后，选子分类重置到第 1 页 | 同套件分页、总数与 CSV 核对 |
| 编辑物料 → 换类 → 关闭／继续编辑 | 原编码只读，草稿受保护，继续编辑保留选择；保存后原 ID 和编码保持 | 同套件；`global-materials.spec.js` |
| 分类查询 → 导出 | 查询条件与排序覆盖所有匹配页；CSV 含 BOM、分类编码和完整路径 | 同套件真实下载读取 |
| 具体公司 → 库存台账 → 分类筛选 | 父／子分类定位相同库存；切到待归类排除已归类库存；数量和公司归属保持 | 同套件库存截图及 API 核对 |
| 其他入库 → 自由选料分类 | 分类选择限制真实服务端候选，选中正确物料 ID；表单保持可用 | 同套件选料截图 |
| 分类读取失败 → 重试 | 显示错误与重试入口，恢复后显示真实分类，不静默展示为空 | 同套件注入 503，随后真实 API 恢复 |
| 公司范围切换、默认仓库 | 全局物料在各公司可查；默认仓库按公司维护，全部公司下有明确禁用原因 | `global-materials.spec.js`、`companies.spec.js` |
| 单笔／批量跨公司调拨 | 继续使用同一全局物料，分别发出／接收记账，草稿及公司校验保持 | `cross-company-transfers.spec.js` 两尺寸 |
| 设置删除、版本冲突、期初导入失败 | 受引用删除被拒绝、不重复提交；冲突和失败保留草稿／预览，不产生部分库存写入 | `settings-failures.spec.js`，使用独立标记的验收库存 |
| 1440×960、1024×768 | 左右树表／折叠筛选面板；树内滚动时折叠标题保持可见；列表和弹窗无整页横向溢出 | 两尺寸截图及视口断言；未使用强制点击 |

| 截图 | 1440×960 | 1024×768 |
| --- | --- | --- |
| 分类树与物料表 | [查看](evidence/material-categories/2026-11-03/material-tree-1440.png) | [查看](evidence/material-categories/2026-11-03/material-tree-1024.png) |
| 库存分类查询 | [查看](evidence/material-categories/2026-11-03/inventory-category-1440.png) | [查看](evidence/material-categories/2026-11-03/inventory-category-1024.png) |
| 业务自由选料 | [查看](evidence/material-categories/2026-11-03/material-picker-1440.png) | [查看](evidence/material-categories/2026-11-03/material-picker-1024.png) |

浏览器整轮范围是 `material-categories.spec.js`、`global-materials.spec.js`、`companies.spec.js`、`cross-company-transfers.spec.js`、`settings-failures.spec.js`，不是所有历史浏览器文件。日志中的引用删除 409、版本冲突 409、无效导入 400 和读取 503 是预期的失败保护验证。普通用户限制通过后端验证，本轮没有新增真实普通用户浏览器身份回归；未接入生产采购自动任务、未做生产部署，实体打印机与纸张输出未验证。
