# 无权限提示页按钮调整发布

2026-12-01 13:28:26（北京时间）已按用户要求正式发布。

桌面进入财务报销且没有访问权限时，不再显示“返回工作台”按钮，保留权限提示。普通加载失败仍可点击“重试”；手机原有入口保持现状。

正式入口：`/maijie-expense/release-20261201-access-no-return/`。保存当前编辑内容后刷新或关闭重开应用加载新版。

## 范围与验证

- 以上一次申报人权限正式发布为基线，隔离源码仅 `frontend/src/App.vue` 一处模板调整；标准构建显式使用 `server.env.docker`，发布前配置预检通过。
- 正式产物验证通过：1440／1024 桌面无权限提示、390 手机兼容、普通错误重试，共 4 个场景；无横向溢出和页面脚本错误。
- 保留旧 HTML 的真实 HTTP 缓存回归通过，新工作台路径正确加载新版。
- 正式入口 HTML、192 个资源哈希及缓存响应头核对通过；旧哈希资源仍可用。匿名访问保护、服务健康检查通过。
- 本次只替换报销前端并刷新 Portal 注册表，后端镜像、数据迁移和权限配置不变。其他应用容器及 Auth 注册表核对一致。统一预览继续运行。

前端镜像：`sha256:c04f562d60d75bfff0d22bd0d29b836e4b51f1ca9f9b7276c2e1386bdcd589c7`。

## 备份和回滚

证据与备份：`backups/apps/maijie-expense/access-no-return-release-20261201/`。写入前已确认 `/dev/sda` XFS，UUID `b6a8a116-d267-4755-b300-758729d7750b`。

已备份切换前数据库、附件、原前端镜像、原发布源码、应用清单及运行配置；备份内容、镜像归档和哈希验证通过。回滚入口会先核对没有后续版本发布，仅恢复原前端和报销入口，不覆盖期间新增业务数据：

```bash
python3 backups/apps/maijie-expense/access-no-return-release-20261201/release.py --rollback
```

验证记录：`result.json`、`tested-build.json`、`evidence/candidate/results.json`、`cache.log`。
