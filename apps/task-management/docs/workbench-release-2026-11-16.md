# 工作台与会议功能正式发布

2026-11-16 用户明确要求“部署”，北京时间 11:35:41 完成正式发布与验证。版本 `workbench-20261116-v1`，上一版为 `node-removal-20261113-v1`。

## 发布范围

- 桌面侧栏新增工作台，汇总六类任务与独立任务提醒；支持搜索、分页、原任务详情及返回恢复筛选。
- 10 天倍数节点提醒、进度回应、双向任务关联、不可变归档快照与独立附件。
- 外来任务 Provider 后端基础及授权隔离；没有注册真实来源或开启外部系统同步，真实接入仍需联调。
- 此前已确认的全部计划周期筛选位置、紧凑样式和数量。

前端、API、跨日 worker 同步更新。迁移 `0077_external_task_foundation`、`0078_task_relations`、`0079_reminder_checkpoints_archive_assets` 已应用。未执行历史任务清理、全员重排、历史节点补发或旧归档批量补拍；当日提醒按已确认规则开始工作。

## 发布与备份

发布目录：`backups/apps/task-management/workbench-release-20261116-KmxpmR/`，已确认实际存储为指定新盘 XFS，UUID `b6a8a116-d267-4755-b300-758729d7750b`。

冻结构建只使用任务应用当前已验证代码与上次发布的共享依赖、运行配置，未发布其他应用工作树。保留上版哈希资源，以供已经打开的页面继续按需加载。

- 发布前数据库及附件：`task-management.dump`、`task-management-uploads.tar.gz`。
- 停止任务 API 与 worker 写入后的切换点备份：`cutover.dump`、`cutover-uploads.tar.gz`；校验和为 `cutover.sha256`。
- 旧镜像归档：`previous-images.tar.gz`；源码及构建输入：`source-and-build-inputs.tar.gz`。
- 新前端镜像：`sha256:0450e7b3bc75be646871541f53665015d489523ec8f2a6fae87c98ebb955b8f7`。
- 新 API／worker 镜像：`sha256:fe569c2d28805197f5b8b11b04c1a4637d741ce297de67a6ba4c72be31b9120c`。

仅替换任务前端、API、worker，原挂载与运行参数保持。生产 PostgreSQL 与其他应用容器 ID、启动时间未变；平台根配置、网关、Auth、Portal 未修改。

## 验证

- 正式数据库备份已在无生产网络的临时 PostgreSQL 完整恢复，三项迁移演练通过。
- 冻结候选镜像 1167 项 PostgreSQL 测试、477 项前端单测、Django check、模型迁移一致性检查全部通过。
- 候选静态页面及正式原入口各 8 项浏览器检查通过，覆盖工作台、详情、返回、提醒草稿／保存保护、归档、周期筛选、删除冲突及保存响应。业务 API 使用模拟数据，没有生产测试写入。
- 修正发布浏览器测试的等待条件，明确等待真实详情与归档数据加载；共用测试夹具补齐新增关联读取接口。没有为测试改变业务实现。
- 正式 HTML、新旧哈希资源、缓存策略、健康接口、未登录接口拒绝访问及 API／worker 代码哈希核验通过。新工作台接口未登录返回 401，测试不伪造正式会话或绕过权限。
- 正式三个服务均 healthy，日志未发现错误。临时数据库、候选前端与提取资源容器均已清理。

证据位于发布目录：`backend-release-tests.log`、`frontend-unit.log`、`migration-rehearsal.log`、`candidate-browser.log`、`published-browser.log`、`public-verification.log`、`task-containers-after.txt`、`deployment-completed.txt`。

## 回退边界

旧镜像、旧 Compose 覆盖配置和切换点数据库／附件备份均已保留。此次新增数据库字段与表，不能仅切旧镜像就认定回退完成；尤其不可让旧代码把外来记录当原生任务处理。需要回退时先停写、保全发布后的新数据，再评估使用成组旧镜像、数据库与附件备份恢复；不自动反向删除新表或覆盖上线后的用户操作。没有执行任何生产恢复。

后续仍遵循先预览、用户明确授权后再部署，本次授权不自动延续。
