# 分类选择界面正式发布

2026-12-01 14:27:05（北京时间）已按用户要求正式发布，申报和审核同步生效。

- 一级分类仅在左侧显示，右侧只显示选中分类的内容。
- 二级分类标题与选项左对齐。
- 二级分类包含三个及以上子分类时独占一行，其余按空间并排。
- 保留跨分类搜索、选中定位、键盘选择及现有科目关联。

正式入口：`/maijie-expense/release-20261201-classification/`。保存当前编辑内容后刷新，或关闭并重开应用加载新版。

## 范围与验证

以上一次无权限页发布源码为基线，仅合入 `ExpenseSelect.vue` 和 `ExpenseClassificationPicker.vue` 两个组件的差异。标准隔离构建显式使用 `server.env.docker`，发布前配置预检通过。

5 项前端检查及正式构建浏览器验证通过：1440／1024 桌面申报和审核中的布局、切换、搜索、键盘、焦点及保存，390 手机原入口回归。分别检查含 1、2、3、4 个子分类的布局，截图已核对。

旧 HTML 的真实浏览器缓存切换验证通过；线上入口、192 个静态资源哈希及缓存响应头核对通过，旧资源继续可用。工作台模块路径、匿名访问保护、服务健康与统一预览均已验证。后端镜像、权限配置、其他应用容器及 Auth 注册表保持原状态。

前端镜像：`sha256:314eb269b58b82d16c044aafd2988356f7474fbeadab1b0a927ed5c03d2a9ced`。

## 备份与回滚

备份和证据：`backups/apps/maijie-expense/classification-switch-release-20261201/`。写入前已确认新盘 `/dev/sda` XFS，UUID `b6a8a116-d267-4755-b300-758729d7750b`。

已备份数据库、附件、原前端镜像、发布源码、应用清单及运行配置，并核验归档和哈希。回滚入口先检查没有后续版本发布，仅恢复原前端及入口，不覆盖期间新增业务数据：

```bash
python3 backups/apps/maijie-expense/classification-switch-release-20261201/release.py --rollback
```

主要验证记录：`result.json`、`tested-build.json`、`evidence/candidate/results.json`、`cache.log`。
