# 完成时间排序发布记录

2026-11-19 11:38（北京时间），用户确认“部署”后，已正式发布期望完成时间和预计完成时间排序。

桌面两列表头提供升降序箭头，支持全量筛选结果的跨页排序，空日期始终在最后。
再次点击同方向取消；排序与操作时间互斥，刷新、分页及视图偏好保留排序。
手机保持原有布局及行为。

## 发布范围

- 仅切换 `feedback-backend` 和 `feedback-frontend`；无数据库模型或迁移变更。
- 前端基于上一正式发布源码，使用 Node 22 Alpine 经统一生产构建入口、显式
  `server.env.docker` 构建。基线重建与线上文件逐字节一致后，仅叠加本次四个前端源文件。
- 后端基于原线上镜像，只叠加排序接口和对应测试；保留原环境、网络、挂载及健康检查。
- 保留旧版静态资源，平台运行配置及其他容器未改变。
- 前端镜像：`sha256:e9ad633dc7dbb72c1c5d47b03c8a371e02ff4f76e30e3253fa5a1c969f61c3fb`。
- 后端镜像：`sha256:5a0b464c31e684d26c8c84d12fc7e221d8381e0a0909d4915450e6852d75604a`。

## 验证

- 生产配置预检、候选后端 check、迁移一致性检查及 83 项后端测试通过。
- 候选镜像、正式网址各通过四组浏览器回归：完成日期排序、操作时间排序、接受时间、预计完成日期。
  覆盖排序切换及取消、翻页、刷新、视图偏好、键盘操作和桌面/手机；业务 API 使用隔离 mock，未操作真实任务或发送测试通知。
- 通过可信后端只读事务直接调用列表视图，对正式 PostgreSQL 的 543 条提议、28 页数据，
  验证两列四种排序全部正确，结果与独立计算的顺序一致。事务为 REPEATABLE READ、READ ONLY，未修改业务数据或授权。
- 公网 HTML 和两份静态资源与候选产物逐字节一致，旧脚本仍可访问，匿名任务 API 仍返回 401。
- 前后端容器健康；运行参数、平台配置和其他容器保持一致。

## 备份和回滚

备份目录：`backups/apps/feedback/completion-date-sort-20261119-113251/`。
写入前确认新盘为 `/dev/sda`、XFS、UUID `b6a8a116-d267-4755-b300-758729d7750b`。
已备份数据库归档、附件、旧镜像、运行源码、静态资源及运行配置，归档与 SHA-256 校验通过。

`approved-source.patch` 和 `source-manifest.json` 保存发布范围；`result.json` 保存上线结果；
`candidate-browser.json`、`public-browser.json`、`production-date-sort.log` 保存验证证据；
截图位于 `evidence/candidate/` 和 `evidence/public/`。

确认目标服务未被后续发布替换后，可执行：

```sh
python3 backups/apps/feedback/completion-date-sort-20261119-113251/release.py --rollback
```

回滚取得平台发布锁后恢复旧前后端镜像，不回退业务数据。
