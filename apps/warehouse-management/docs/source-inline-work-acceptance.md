# 来源单办理抽屉内切换验收

日期：2026-10-23。范围为仓储前端来源单办理容器；不修改后端 API、数据库、共享平台组件或原型文件。

## 实现结果

- 采购收货、委外收货、生产入库、销售出库和生产领料都在来源详情抽屉内切换到“办理”页签。
- 嵌入办理表单不再创建第二个弹窗、遮罩或独立焦点陷阱；来源抽屉底部承载唯一办理操作栏。
- 已确定来源时隐藏来源查询、重复选择和公司选择，表单直接使用来源真实 ID 及所属公司。
- 采购、委外和生产收货成功且刷新成功后自动切换到入库记录；失败保留草稿，刷新失败保留结果锁定并提供重新加载入口。
- 销售出库和生产领料保留原有审核、备货、实领及确认出库步骤；实际单据详情中的质检、上架、退货和备货操作仍使用独立弹窗。
- 页签切换、返回详情、关联记录、关闭、Escape、遮罩、公司切换和历史导航继续经过统一未保存／忙碌保护；关联详情返回恢复来源上下文。

## 验证结果

| 检查 | 结果 |
| --- | --- |
| 前端单元测试 | 197 项通过 |
| 前端构建 | 通过；保留既有 XLSX 约 500 kB chunk 提示 |
| 来源抽屉定向回归 | 6 项通过，覆盖 1440×960、1024×768、五类来源、单抽屉、焦点和未保存保护 |
| 详情与失败保护回归 | 30 项通过；包含提交中禁止离开、失败保留草稿及关联详情返回 |
| 业务流程回归 | 29 项通过；包含采购、委外、生产、销售、领料、质检、上架、退货、备货和调拨 |
| CSV／期初预览回归 | 1 项通过 |
| `appctl.py check --skip-secrets` | 通过 |
| 仓储范围 `git diff --check` | 通过 |

浏览器回归通过本地 Gateway `127.0.0.1:18081`、真实 Auth、PostgreSQL 和 Chromium 运行。写入用例只使用已有 `AC-` 记录或带 `warehouse-acceptance:e2e:` 标记的本地验收记录；未清理开发数据。

实体打印机、纸张输出和生产环境部署不在本次验证范围内。完整浏览器报告及截图位于仓储 `.runtime/browser-report/` 和 `.runtime/browser-results/`，不进入交付包。

## 复现命令

```bash
npm --prefix apps/warehouse-management/frontend test
npm --prefix apps/warehouse-management/frontend run build
npm --prefix apps/warehouse-management/frontend run test:e2e -- source-inline-work.spec.js
npm --prefix apps/warehouse-management/frontend run test:e2e -- detail-navigation.spec.js source-detail.spec.js
python3 scripts/appctl.py check --skip-secrets
git diff --check -- apps/warehouse-management
```
