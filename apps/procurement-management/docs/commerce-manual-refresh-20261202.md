# 流程节点主动刷新商务订单

已于 2026-12-03 09:22:18（北京时间）随 `all-pending-20261203-090152` 正式发布，0124 已应用，后端及商务同步 worker 已配套。见[上线记录](deployment-all-pending-20261203-090152.md)。

采购人员在「流程节点」点击「刷新」后，商务同步 worker 会在下一轮可执行时提前拉取增量。服务端接入全部已发布新增、修订、撤回及取消事件。页面随后按当前账套、节点、筛选和分页读取有权查看的采购任务。

- `POST /api/procurement-management/commerce-integration/refresh` 接收空对象，返回 HTTP 202 和字符串 `item.generation`。`GET /api/procurement-management/commerce-integration/refresh/{generation}` 返回 `item.status`，可为 `queued`、`running`、`retrying`、`unavailable` 或 `completed`。两个入口均按当前有效身份检查采购工作台权限。
- 迁移 `0124_commerce_manual_refresh` 在现有同步状态保存轮次。同一时刻最多处理一轮并合并下一轮请求。正在使用既有游标时先处理完原分页，再查询最新增量。接入异常遵循原重试和人工处理规则，商务发布和采购接入继续记录原有审计。
- 页面等待和刷新列表时保留已有行与统计。超过 20 秒恢复按钮并读取当前数据，有效页面最长继续检查至发起后 2 分钟。同步完成后刷新列表和未在编辑的当前任务详情。

## 验证结果

- 隔离 PostgreSQL 验证从 `0123` 增量升级，已有检查点、游标、分页边界和错误状态保留。Django 检查和迁移一致性检查通过。
- 29 项商务接入回归通过，包括跨账套提前接入、修订复用任务、撤回、并发合并、新旧多页游标、租约恢复、失败退避和有效代理权限。测试使用隔离采购数据库及受控商务发布响应。
- 463 项前端单元测试、13 项浏览器场景通过。浏览器覆盖保留旧结果、超时后自动更新、草稿保护、切换账套、旧后端兼容、流程分类及统一预览启动。
- 隔离源码使用统一入口显式指定 `server.env.docker` 完成构建。未产生新的技术债务。

## 预览与上线核对

统一预览使用正式登录和 API。新增能力以 `features.manualCommerceRefresh` 为准，正式后端已配套；连接其他旧后端时，预览会提示并继续刷新采购已有数据。[统一前端预览](https://oa.hzmaijie.com:4433/__preview/start?app=procurement-management)

正式切换时，按平台备份和发布流程应用 `0124`，配套更新采购后端及运行 `run_commerce_procurement` 的 worker。确认 worker 健康、商务定时轮询和已有游标正常，再更新正式前端。切换后用授权账号核对「流程节点」刷新请求返回 202，轮次完成后按原查看范围更新，进度视图的刷新继续使用列表入口。
