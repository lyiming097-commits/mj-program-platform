# 接收与延期深查正式发布（2026-11-25）

版本：`task-acceptance-audit-20261125-v1`。北京时间2026-11-25 12:00:19完成前端、API和跨日worker切换，12:01:37完成正式验收与发布收尾。前后端 `server` 镜像标签已指向本轮版本。

## 生效内容

- 接受弹窗540px，上行只读“要求完成日期”，下行必填“预计完成日期”默认取上行；日期和倒计时对齐。
- 延期时显示橙色“延N”气泡及必填富文本，必须含实际文字；主按钮为橙色“接收并提交延期申请”，普通接收为蓝色“接收”，取消在右。改回不延期保留隐藏草稿但不提交，批准前要求日期保持。
- 修复同值轮询误报任务变化，以及新延期原因沿用旧申请、迟到核对响应、提交失败遗漏冲突、核对申请ID后反复锁定、池刷新丢草稿、嵌套Esc与输入法、隐藏编辑器焦点和早期年份倒计时等问题。详细九项问题见 [深查记录](acceptance-deep-audit-2026-11-25.md)，弹窗规则见 [设计与验证](acceptance-dialog-and-refresh-2026-11-25.md)。

独立接受和拖动仅新增引用的规则保持。本轮仅包含相对上个正式版本的五个运行时文件：`pool_acceptance.py`、`TaskProcessActionDialog.vue`、`TaskWorkflowStatusPanel.vue`、`TaskWorkspace.vue`、`taskDeadlineBadge.js`。工作台、依赖和共享组件均沿用正式基线，工作区无关修改没有带入。

## 构建、备份与数据边界

发布目录：

`/usr/local/mj_program_platform/backups/apps/task-management/task-acceptance-audit-release-20261125-PZGiNt/`

写入前确认备份所在设备为 `/dev/sda`、XFS，UUID为 `b6a8a116-d267-4755-b300-758729d7750b`。目录保存冻结源码、文件清单、原镜像、私有容器配置、数据库 `database-before.dump` 和附件 `uploads-before.tar.gz`，备份完整性与哈希均通过。

使用 `scripts/frontend-release.py build --app task-management --env-file server.env.docker --source-root <隔离源码根目录>` 显式生产配置构建，预检通过；候选前端保留上版哈希资源供已打开页面加载。仅停止目标API和worker完成一致性备份，再以 `--no-deps` 更新目标服务；数据库未重启。无schema变更、依赖变更、待执行迁移或历史初始化，明确关闭启动迁移及syncdb，未重复116条历史任务池初始化。

备份与只读核验窗口前后数据库所有表和序列摘要一致。恢复正常业务后用户写入不属于上述一致性比较范围。92个非目标容器的身份、启动状态及目标服务挂载保持。

## 验证结果

- 候选与正式编译产物浏览器各13项全部通过，另14项源码夹具通过，分开统计。覆盖双窗同步、任务池草稿／权限保护、接受工作区和共享详情。业务API全部模拟，没有写生产测试数据。
- 候选、切换期间及正式发布后的真实接口只读探针各30项通过，数据库连接与事务强制只读，沿用真实身份授权，不放开权限。
- 正式55个静态资源及入口与候选匹配，上版入口资源仍保留；未登录受保护接口返回401。API、前端、worker和统一预览健康，三个正式服务重启次数为0，检查日志无错误或警告标记。
- Django检查、模型缺漏检查及无待迁移检查通过。发布控制器14项隔离故障／恢复模拟通过。
- 开发期另有PostgreSQL81项（含3项真实并发、0跳过）、前端单元38项及浏览器27项通过，详见开发文档；不把这些结果描述为所有平台接口或真实用户端到端写入验收。

初次候选浏览器运行遇到源码服务冷启动失败及Node负向用例过滤统计不符，原失败证据保留于 `browser-tests/candidate`；仅修正验证runner，改用明确正向用例名后完整重跑成功，冻结业务源码及发布产物未修改。实际使用的验证副本为发布目录下 `browser-check.py`，配套当前工作区 `frontend/scripts/verify-acceptance-release.py`。

关键证据：`evidence/release-complete.json`、`evidence/cutover-complete.json`、`evidence/post-release-review.json`、`evidence/production-data-{before,after}.json`、`evidence/published-api-probe.json`、`evidence/public-assets.json`、`browser-verified/{candidate,production}/results.json`。

发布验收后已清理临时候选前端 `task-acceptance-audit-candidate-20261125` 和只读探针 `task-acceptance-audit-probe-20261125`。正式服务及统一预览保留，备份、截图、日志和发布证据保留。

## 回退范围

上一正式版本为 `task-independent-acceptance-20261125-v1`，冻结源码及本轮旧镜像备份均保留。本次没有schema迁移，可在核实线上状态与兼容性后受控恢复旧服务镜像；不得因此整库覆盖上线后新增的真实业务数据。切换前失败会恢复旧API及worker，切换后需先核查已发生的写入，不能盲目重跑切换或数据库恢复。接受弹窗与延期原因校验须前后端配套管理。
