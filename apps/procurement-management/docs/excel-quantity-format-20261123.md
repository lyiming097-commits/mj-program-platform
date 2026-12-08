# Excel 数量显示格式修复

2026-11-23。开发完成，尚未正式发布。

## 处理范围

钣金、木工及装配任务单共用的 Excel 导出此前对数量使用 `0.######`，整数会显示为 `10.`。现在按原始 Decimal 去除末尾零后的有效小数位生成格式：整数为 `0`，`1.250000` 为 `0.00`，`0.000001` 为 `0.000000`。

原数值及超过 15 位有效数字时转为精确文本的保护保持现状。保留已有到料日期等工作树修改，无数据库、前端或模板变更。

## 验证

- 新增无数据库依赖的 `ProductionExcelNumberFormatTests`，修复前复现失败，修复后通过。钣金、木工及装配各覆盖 9 个数量，共 27 个子场景：零、整数、带末尾零的小数、六位小数、15 位有效数字边界及超长精确文本。
- 从实际生成的 XLSX 重新读取单元格，核对数值、类型及数字格式；独立 SSF 兼容格式器确认 `0`、`10`、`1.25`、`10.000001`、`0.000001` 无多余小数点，超长文本原样保留。未以真实 Microsoft Excel 客户端进行界面验收。
- `manage.py check` 通过。测试使用内存 SQLite 配置，测试运行器确认未使用数据库，不访问生产数据。

运行命令（采购后端目录，使用该 App 虚拟环境）：

```bash
DB_ENGINE=sqlite SQLITE_NAME=:memory: python manage.py test procurement_management_api.business_tests.test_production_excel_numbers --verbosity 2
DB_ENGINE=sqlite SQLITE_NAME=:memory: python manage.py check
```

## 交付边界

尚未正式发布；发布后需重新导出，已下载文件不会自动变化。本次没有新增技术债务或临时妥协，无需数据库迁移。后续按采购 App 既有流程配套发布并核验正式下载文件。
