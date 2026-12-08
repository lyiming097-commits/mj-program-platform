# 申报不含税价编辑正式发布

2026-12-01 17:01:11（北京时间）前后端已正式发布。

桌面申报的费用明细表格和详情支持修改“不含税价”。未手填时自动计算，手填后独立保存，清空按 0 保存；审核逐笔金额及汇总使用相同值。服务端会话能力版本已更新为 2，正式入口及统一预览连接的生产 API 均支持保存。

正式入口：`/maijie-expense/release-20261201-manual-net/`。工作台入口同步更新；已打开的旧页面需重新加载会话及前端版本，有未保存内容时应先妥善保留。

## 发布范围与验证

以 `bearer-field-style-release-20261201/source` 为正式基线，沿用已通过显式 `server.env.docker` 标准构建及浏览器验证的产物，逐文件核对源码和产物哈希。后端镜像只覆盖 `accounting_amounts.py`、`services.py`、`views.py`，其中 `views.py` 只合入金额编辑能力版本变更。工作树中未发布的 OFD/OCR 改动没有合入。

- 36 项前端金额与请求检查，以及最终构建的 6 个申报场景、3 个财务节点显示场景，沿用已验证且哈希一致的证据。
- 39 项后端检查在隔离 PostgreSQL 中完成，包括申报保存／提交／重开、零金额、非法金额、审核修改及并发冲突。首次同批运行时，前一个事务测试清空初始化申报权限，导致最后一个并发测试准备数据时返回 403；该用例未修改，在新建隔离数据库中独立运行通过。共执行 40 次，最终覆盖 39 个不同用例，无未解决失败或跳过项，首次日志与补验日志均保留。
- 候选后端 `check`、迁移一致性检查通过，没有模型或数据库结构变更。
- 旧页面真实浏览器 HTTP 缓存回归通过，新工作台入口能加载新版本，旧哈希资源继续保留。
- 线上入口、192 个静态资源哈希、缓存响应头、Portal 模块路径和后端业务源码哈希核对通过。后端已加载版本 2，手填金额、0 及自动计算分支检查通过。
- 前后端、数据库、Portal、网关及统一预览健康。匿名接口保护有效；Auth 注册表和其他应用容器保持不变。没有向真实报销单写入测试数据。

前端镜像：`sha256:517e5bd96e8746d52177120f9adfb87ceee1cf199ce12496d4ad7c95b2380452`。

后端镜像：`sha256:46aad075b5f65007c05c82efa97e09ec6cc00615a7c850dec9926257759116f6`。

## 备份与回滚

备份及证据：`backups/apps/maijie-expense/manual-net-release-20261201/`。

按 2026-12-01 更新的[备份存储规范](../../../docs/operations/backup-storage.md)，使用统一 mergerfs 存储池，写入前通过四块 XFS 磁盘 UUID、实际分支和备份路径校验。已保存数据库发布前及切换时快照、附件、前后端原镜像、原发布源码、清单及运行配置，并验证归档和哈希。

回滚命令会检查没有后续版本覆盖，仅恢复应用版本及入口，保留期间新增业务数据：

```bash
python3 backups/apps/maijie-expense/manual-net-release-20261201/release.py rollback
```

主要证据：`result.json`、`tested-build.json`、`tested-image.json`、`backend-result.json`、`backend-initial.log`、`backend-concurrency.log`、`cache.log`、`live-verification.json`、`storage-validation.json`。
