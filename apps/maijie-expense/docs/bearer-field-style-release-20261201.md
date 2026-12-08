# 承担人编辑字段样式发布

2026-12-01 14:43:20（北京时间）正式发布，申报和审核同步生效。

费用承担人编辑弹窗中的部门、费用承担人、承担金额统一使用共享表单控件，等高、白底灰边，圆角、字体和内边距一致。部门／人员选择、分摊金额校验、保存和原手机界面沿用现有规则。

正式入口：`/maijie-expense/release-20261201-bearer-fields/`。保存当前编辑内容后刷新或关闭重开应用加载新版。

## 验证与范围

以分类选择界面的正式发布源码为基线，仅合入 `frontend/src/components/expense/ExpenseDepartmentBearerRows.vue`。标准隔离构建显式使用 `server.env.docker`，配置预检通过。

正式构建浏览器检查通过：1440／1024 的申报和审核逐项核对三个控件的高度、边框、颜色、字体、行高和内边距；部门／人员选择、金额合计不符时禁止保存、70＋30 分摊保存正常；390 手机原界面回归通过。测试使用隔离业务 API，未写真实单据。

旧 HTML 的真实浏览器缓存切换检查通过；线上入口、192 个资源哈希和缓存响应头核对通过，旧资源继续可用。工作台模块路径、匿名访问保护、服务健康和统一预览检查通过。后端镜像、业务权限、其他应用容器及 Auth 注册表保持原状态。

前端镜像：`sha256:51fa31df4e2a39edfc4f7db97c70a0a695f1ca20166b34def482e189588901c9`。

## 备份与回滚

备份及证据：`backups/apps/maijie-expense/bearer-field-style-release-20261201/`。写入前确认 `/dev/sda` XFS，UUID `b6a8a116-d267-4755-b300-758729d7750b`。

已备份数据库、附件、原镜像、发布源码、清单及运行配置，并验证归档与哈希。回滚入口先检查没有后续版本发布，仅恢复前端与入口，不覆盖期间新增业务数据：

```bash
python3 backups/apps/maijie-expense/bearer-field-style-release-20261201/release.py --rollback
```

主要证据：`result.json`、`tested-build.json`、`evidence/candidate/results.json`、`cache.log`。
