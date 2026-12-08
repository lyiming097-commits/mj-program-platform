# 合同公司账套展示（2026-11-20）

合同窗口顶部的“公司账套”复用采购单编辑的纯文本变体，以标签与账套名称展示，移除只读输入框外观及 Tab 焦点。账套继续由采购单归属确定；组件仅在账套只读时采用纯文本，独立新建业务仍保留必要的账套选择。

产品代码仅调整 `ProcurementFormHost.vue` 对既有 `OperationLedgerField` 的变体传值，无新增样式、后端、迁移或生产数据修改，保留工作树其他改动。

验证结果：

- 合同与采购单编辑分别检查 768、1024、1440px，共六组；长名称完整可读，账套区域无输入控件、不占用 Tab 焦点，页面无横向溢出。人工查看合同窄、宽窗口截图。
- 复用既有采购单整单供货关系浏览器回归，3/3 通过，覆盖保存、关系失效留稿和失败重试。
- 冻结当前源码，使用 `python3 scripts/frontend-release.py build --app procurement-management --env-file server.env.docker --source-root <冻结源码根> --out-dir <产物目录>` 构建通过。沿用既有大分块提示。
- 统一预览健康接口正常，采购预览组件返回 200 且包含本次传值；外部入口未登录返回 401，保留登录保护。浏览器验证使用隔离夹具，未在生产创建或修改业务记录。

修改前文件、冻结源码、哈希、构建与浏览器日志、六张截图及 `layout-results.json` 保存于 `backups/apps/procurement-management/contract-ledger-display-20261120-051132/`。写入前确认 `/dev/sda` XFS，UUID `b6a8a116-d267-4755-b300-758729d7750b`。

已更新[统一前端预览](https://oa.hzmaijie.com:4433/__preview/start?app=procurement-management)，尚未正式发布。无新增技术债务或临时业务妥协；剩余 P1 为预览确认后正式发布和上线核验。
