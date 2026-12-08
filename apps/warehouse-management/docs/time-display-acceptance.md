# 时间显示统一验收

日期：2026-10-23。范围为仓储前端的展示层；后端响应、数据库、共享日期选择器、其他 App 和原有工作树改动均未由本任务调整。

## 显示契约

| 场景 | 规则 |
| --- | --- |
| 业务、订单、计划及入库日期 | `2026-10-23` |
| 库存列表最近变动、最近动态、条码最近打印 | `2026-10-23 14:32`；时间戳悬停显示完整秒及“北京时间” |
| 详情操作时间、处理记录、库存流水、审批、下推及单据打印预览 | `2026-10-23 14:32:18` |
| 纯日期 | 始终保持日期精度，不补零点；最近动态如果只提供业务日期，也只展示日期 |
| 空值或非法日期 | `—`；原有“暂无记录”“未记账”等上下文说明保留。非法值不冒充尚未办理 |

本地工具 `frontend/src/utils/dateTime.js` 提供 `formatDate`、`formatDateTime`、`formatDateTimeSeconds`。明确偏移及 UTC 时间戳按 `Asia/Shanghai` 转换；严格可识别的无时区 `YYYY-MM-DD HH:mm[:ss[.fraction]]` / `T` 文本视为北京墙上时间，不经过浏览器本地时区。拒绝歧义格式和无效年月日、时间、偏移。

`WarehouseTime.vue` 负责模板展示、分钟级悬停标题及缺失说明，保留原始 `datetime` 属性。来源详情展示投影和打印预览使用同一工具。原始 Store/Adapter 数据、版本、查询、排序、CSV、服务端业务日和图表月日标签保持原口径。未增加相对时间、时钟或跨日自动刷新。

## 自动化结果

| 检查 | 本轮结果 |
| --- | --- |
| `npm --prefix apps/warehouse-management/frontend test` | 208 / 208 通过；新增日期时间专项 7 项，包含多组边界案例 |
| 前端构建 | 通过；保留现有 SheetJS 约 500 kB 分块提示 |
| 相关 Playwright | 同一整轮 13 / 13 通过，约 1.5 分钟 |
| `python3 scripts/appctl.py check --skip-secrets` | 21 个 App manifest 通过；按命令约定未检查 Secret |
| `git diff --check -- apps/warehouse-management` | 通过 |

单元测试覆盖 UTC、正负偏移、跨日跨年、闰日、微秒、非法时间、空值、无时区历史文本和纯日期；在 UTC、北京、洛杉矶、伦敦四种宿主时区验证输出一致。测试也验证展示不修改原始响应、适配后的版本/时间、业务日、排序顺序与库存流水 CSV，以及五类打印模板的时间格式。

浏览器专项使用真实本地 Gateway、既有 Auth 管理员会话和既有记录，只替换 GET 响应中的指定展示时间，使跨年测试具有确定性。已有销售验收单的审批时间可能为空，因此测试响应专门为该展示字段提供时间；不写入数据库、不补造真实审批。空时间和业务说明另有独立组件测试。专项监控并阻止仓储业务写请求，结果为零次；打印只打开预览，不点击登记打印。

相关整轮命令：

```bash
PLAYWRIGHT_HTML_OUTPUT_DIR=../.runtime/time-display-report \
  npm --prefix apps/warehouse-management/frontend run test:e2e -- \
  date-time.spec.js pages.spec.js printing.spec.js \
  --grep 'Beijing list|shared time|six business pages|business dialog protects|A4 PDF' \
  --output=../.runtime/time-display-results --reporter=list,html
```

## 浏览器覆盖与证据

- `1440×960`、`1024×768`，`Asia/Shanghai` 和 `America/Los_Angeles`：库存分钟及悬停标题、库存详情/流水秒、采购来源日期、入出库处理记录、销售审批和打印预览、盘点处理记录、条码打印时间、总览动态；六页无整页横向溢出。
- 六页直接加载与刷新、前进后退、未保存确认、Escape、Tab 焦点限制及归还；沿用已有回归用例。
- 入库、出库、调拨、生产领料、采购退货五类 A4 单页/多页 PDF；保留明细、合计与签字位置。

HTML 报告：`.runtime/time-display-report/index.html`。专项截图位于 `.runtime/time-display-results/date-time-*/`，包含 `inventory-list.png`、`inventory-ledger.png`、`source-detail.png`、`movement-history.png`、`sales-approval.png`、`print-preview.png`、`sales-print-preview.png` 和 `barcode-print-times.png`；两个尺寸的库存流水和销售审批截图已人工查看。证据为本地运行产物，不作为源码提交。

## 验证边界

本轮执行相关浏览器子集，未重跑整个仓储业务浏览器套件或后端 PostgreSQL 测试；未改后端行为、记账和迁移。实体打印机与纸张输出未验证，PDF 和打印预览通过不等于实体打印验收。
