# 来源单分组详情验收

日期：2026-10-21。范围为入库、出库来源抽屉；未修改后端、数据库、原型或实际单据详情的字段布局。

## 实现结果

- 详情页签改为基本信息、办理进度、物料明细。基本信息使用双列，备注跨列；长中文和连续单号换行，缺失信息显示“—”。
- 采购、委外和生产入库展示需求／计划、实际入库、待办理／待上架和剩余额度；销售、生产领料保留实际出库／领料、待出库及剩余量；调拨分别读取真实发出和接收事实。所有数量按单位分别汇总，沿用六位小数工具。
- 生产入库读取完工明细，生产领料读取投料明细。未提供的进度保持未知，不根据当前已加载单据估算；未标注单位单独提示。
- 物料表保留编码、名称、规格、单位、数量进度和已有位置，移除重复单据列、筛选、排序及“详情／办理”行内按钮。宽表仅在内部滚动。
- 公司自定义字段按启停、排序和来源字段投影到基本信息或明细；核心详情持续显示。详情使用公司的完整配置，不受列表临时隐藏列影响。
- 保留既有页签、办理表单、底部操作、全部公司只读、未保存确认和业务限制；关联详情关闭后返回原来源页签并恢复触发按钮焦点。

新增只读组件 `MovementSourceDetail.vue` 和纯数据投影 `movementSourceDetail.js`；来源抽屉继续负责办理、关联记录及离开保护。

回归中另外修复两个现有加载问题：实际记录被错误地用来源类型作为匹配键而丢失；详情请求更新同公司快照后反复重新触发加载。实际记录现在按单据类型与真实 ID 匹配，同 ID 的出库、调拨不会串单；单据详情仅在类型、ID 或公司值变化时重新加载。

## 验证结果

| 检查 | 结果 |
| --- | --- |
| 前端测试 | 124 项通过，包含新增的 8 项详情投影与关联记录测试 |
| 来源详情浏览器回归 | 18 项通过，覆盖六类来源、全部公司只读、长文本和未保存／关联详情返回 |
| 原有表头筛选布局回归 | 8 项通过 |
| 上述浏览器用例一次整轮运行 | 26 项通过，两个桌面尺寸，无强制点击 |
| 前端构建 | 通过；保留既有 XLSX 独立包约 500.06 kB 的体积提示 |
| 平台检查 | 通过，按命令跳过 Secret 文件 |
| 仓储范围差异检查 | 通过 |

浏览器通过本地 Gateway `127.0.0.1:18081`、真实 Auth 与既有 PostgreSQL 验收记录运行，尺寸为 1440×960、1024×768。只查看、填写未提交备注、切换、放弃和关闭，没有仓储业务写请求；没有初始化或清理数据。长文本压力用例仅替换浏览器中已渲染的备注文字，明确不修改来源快照或数据库。

### Gateway 加载策略测试状态（单独记录）

计划提及的两项历史失败在当前工作树中未复现。本轮修改前的基线为 116 项全部通过；最终为 124 项全部通过，包含 `warehouse-gateway.test.js` 的按页加载、总览延迟读取、并发共享、弹窗范围和定向刷新测试。此处记录本次实际结果，不将历史失败继续列为当前阻塞，也不替代完整业务写入回归。

## 复现命令

平台根目录：

```bash
npm --prefix apps/warehouse-management/frontend test
npm --prefix apps/warehouse-management/frontend run build
python3 scripts/appctl.py check --skip-secrets
git diff --check -- apps/warehouse-management
```

仓储 `frontend/` 目录，测试期间不修改前端文件：

```bash
npx playwright test tests/browser/source-detail.spec.js \
  tests/browser/table-header-filters.spec.js --reporter=list
```

本次为相关浏览器回归，未执行会新增验收单据的完整业务套件。

## 截图证据

截图位于仓储 `.runtime/`，不进入源码交付；再次执行 Playwright 可能覆盖 `browser-results/`。

| 场景 | 路径（相对仓储目录） |
| --- | --- |
| 采购分组详情，1440×960 | `.runtime/browser-results/source-detail-inbound-采购订单-grouped-source-detail-at-1440px/inbound-采购订单-1440.png` |
| 采购分组详情，1024×768 | `.runtime/browser-results/source-detail-inbound-采购订单-grouped-source-detail-at-1024px/inbound-采购订单-1024.png` |
| 销售详情，1440×960 | `.runtime/browser-results/source-detail-outbound-销售订单-grouped-source-detail-at-1440px/outbound-销售订单-1440.png` |
| 调拨详情，1024×768 | `.runtime/browser-results/source-detail-outbound-调拨单-grouped-source-detail-at-1024px/outbound-调拨单-1024.png` |
| 长文本，1024×768 | `.runtime/browser-results/source-detail-source-detai-86b62-out-page-overflow-at-1024px/source-detail-long-text-1024.png` |
| 关联入库详情，1024×768 | `.runtime/browser-results/source-detail-source-detai-37bf4-ed-actual-records-at-1024px/linked-inbound-1024.png` |
| 明细内部滚动补充检查，1024×768 | `.runtime/screenshots/source-detail-1024-materials.png` |

同目录还包含委外、生产入库、生产领料及另一尺寸的对应截图。补充检查中明细容器宽 472px、内容宽 1290px，可用方向键内部横向滚动；页面没有横向溢出。
