# 识别后端发布（2026-11-13）

用户明确要求“发布识别后端吧”，于 2026-11-13 09:53（北京时间）完成报销识别后端发布。

## 上线内容

- 铁路电子客票、纸质客票及明确标注出行信息的航空客票，分别返回出行日期和开票日期。铁路 PDF 缺少出行日期文本时，补做同一发票的图片识别；航空原生文本金额提取沿用原有路径。
- 铁路电子客票缺少税额及不含税金额时，支持保存时独立重算并保留来源；票面、人工数值及人工清空仍优先。
- 会话能力版本 `invoiceTaxRulesVersion` 为 2，统一预览刷新会话后可使用识别日期及计算金额保存。
- 正式前端入口仍为 `/maijie-expense/release-20261112-detail-improvements/`。本次按授权只发布后端，日期表单及可抵扣税额概览继续保留在统一预览。
- 未批量更新历史单据，已识别的旧记录不会自动重识别；没有数据库结构变化。

统一预览：<https://oa.hzmaijie.com:4433/__preview/start?app=maijie-expense>。先保存当前编辑内容，再刷新进入预览获取新会话能力。新上传票据会使用新识别逻辑；原票据识别不到明确日期时仍需按票面人工核对。

## 验证

以发布前线上后端镜像为基础，只覆盖 4 个业务文件和 2 个对应测试文件。候选镜像全量测试发现 217 项，214 项通过，3 项既有 PostgreSQL 并发测试在隔离 SQLite 环境跳过；Django 系统检查及迁移检查通过。全量回归发现并修正了航空票据多余图片识别的问题。

上线验证检查运行镜像和全部覆盖文件哈希、能力版本 2、数据库迁移状态、公开就绪接口及匿名会话／报销单／识别接口拒绝访问。在线上容器内以合成文本执行纯识别和计算验证：开票日期 2026-10-30、出行日期 2026-10-28、票价 24 元 → 税额 1.98 元、不含税金额 22.02 元。没有用真实账号创建或修改生产报销单。

报销后端健康，统一预览健康；平台运行配置、前端入口及其他容器身份、镜像和启动时间均保持一致。网关完成配置检查和热重载，以更新后端容器地址。

发布镜像：`sha256:4a8794ae4fde1832eccc4159758403d01a052d05e44516216b8a3f04a8937c55`。

## 备份和回退

备份及发布证据位于 `backups/apps/maijie-expense/recognition-backend-20261113-release/`，底层为 `/dev/sda` XFS，UUID `b6a8a116-d267-4755-b300-758729d7750b`。执行前已核实挂载。

- `previous/expense-before.dump`、`expense-prepublish.dump`：数据库备份，均通过 `pg_restore --list` 校验。
- `previous/media.tar.gz`：附件备份，已完整读取验证压缩包。
- `previous/backend-image.tar`：旧镜像备份，归档及 SHA-256 已记录。
- `previous/maijie_expense_api/`：被替换文件的旧版源码；`rollback.private.json`：原服务配置。
- `source-changes.json`、`prepared.json`、`result.json`：来源哈希、备份哈希和上线验证结果；`tests.log`、`check.log`、`migrations.log`、`smoke.log`：候选镜像验证。

需要回退时，在确认没有后续版本发布后执行：

```bash
python3 backups/apps/maijie-expense/recognition-backend-20261113-release/release.py --rollback
```

脚本持有平台发布锁，拒绝覆盖后续后端版本，仅恢复旧镜像并刷新网关；不会自动回灌数据库。
