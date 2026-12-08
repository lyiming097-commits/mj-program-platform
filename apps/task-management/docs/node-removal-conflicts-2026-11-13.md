# 删除位置的并发冲突修复

本批接续用户指定对话 `01a1d43c-99b7-7153-8a79-33836d415a06`，只修复删除／移除位置的并发判断及冲突恢复。上一批正式基线为 `cycle-archive-20261113-v1`。用户明确要求部署后，已于北京时间 2026-11-13 18:08:44 正式发布 `node-removal-20261113-v1`，没有迁移、初始化或生产测试删除。

## 问题与边界

普通标签删除走 `POST task-nodes/batch-remove`，原本与所有任务共用严格工作区 revision。其他人修改无关任务也会使删除失败；失败只提示、不刷新，连续操作继续提交旧版本。

删除位置还会提升未选中下级、重排同级，最后一个标签位置消失时会退役标签内容，所以不能仅放宽全局版本或只检查选中 nodeVersion。

## 后端协议

- 工作区新增 `scopedNodeRemoval: true` 能力标识。
- `POST task-nodes/removal-preview` 为只读核对接口，传原 `sources[{kind,id,nodeVersion,taskId,taskVersion,sourceTreeKey}]`、`revision`、`orgRevision`。核对原身份、内容与位置版本、实际权限；不会把旧对象静默升级成新对象。
- 返回 `removalToken`、当前 `revision` 和 `orgRevision`。凭据有效期 15 分钟，签名绑定工作区、有效用户、操作者、完整选择及实际影响范围摘要，不返回隐藏节点名称或结构。
- `POST task-nodes/batch-remove` 与 `DELETE task-nodes/{id}` 可提交凭据。完整有效凭据允许正整数、非未来的旧工作区版本；无凭据的旧客户端仍严格匹配全局版本，非法凭据不得降级绕过校验。公共 `_lock_revision()` 未修改。
- 影响范围包括所选位置／关联内容版本、本体身份、父容器、直属下级、受影响同级顺序、标签其他活动普通／日期／合集／任务池位置的成员情况。无关兄弟任务标题、其他分支下新增任务、其他日期的无关内容不纳入摘要。
- 预检和执行均持有工作区行锁；事务内重新读取组织版本、权限、节点和影响范围，匹配后才执行原提升、排序、退役、审计、revision 递增与撤销记录。任一选中项失败整批回滚。
- 核对普通树新增、移动、复制／引用、转换、分组、删除／撤销及跨视图引用、日期／池写入口，均沿用工作区先行锁；跨日 worker 也先锁工作区。保留组织版本严格检查及拿锁后的权限缓存清理。

任务本体的全局删除和含本体的 `tree-nodes/batch-delete` 继续使用严格全局校验，不套用位置删除凭据，不扩大创建人专属删除权。前端多选若全是标签／引用，在新能力下使用位置删除入口；含本体仍走原全局删除入口。

## 前端行为

确认弹窗打开时核对范围，确认按钮显示“正在核对…”并禁用；可取消，迟到响应不能修改另一条确认。核对完成后才允许提交。普通确认也冻结打开时的工作区版本，避免背景读取悄悄更新确认依据。

明确的版本／位置／失权错误会关闭旧确认并刷新当前工作区与权限，显示“相关数据已更新，本次未删除。请核对后重新操作”。不自动再次发起删除。刷新失败明确提示；普通业务 409（例如旧标签同级名称冲突）保留原错误，不误认成版本冲突。

恢复绑定当前身份、视图和窗口操作上下文，保留缩放、展开状态并按真实 ID 重新解析选择；未保存编辑存在或读取期间产生草稿时，不覆盖草稿，提示先处理编辑后手动刷新。日期删除继续使用原日期结构版本，仅补上同样的冲突恢复。

兼容旧 API：未提供能力时，不调用新预检接口，保留严格旧删除协议并启用前端冲突恢复。本次前端和 API 已同步发布，正式入口及连接生产 API 的统一预览均可使用新局部并发校验；热预览本身不等于后台发布。

## 发布前验证

- 独立 PostgreSQL 17：58 项相关测试通过，覆盖无关内容／分支／日期变更、目标改名／移动／转换、下级增删移入移出、旧分类顺序、标签其他位置、旧客户端严格检查、非法／过期凭据、身份及选择不匹配、未来／非法 revision、引用保留本体、多选孙节点提升、最后位置退役与撤销、失权整批回滚。
- 新增独立连接并发测试：写事务先持有工作区锁并插入下级或撤销权限，另一连接到达锁语句后释放写事务；删除获取锁后必须按已提交事实拒绝，节点和删除审计均无误写。
- 前端 475 项单测通过；浏览器 7 条流程通过，包括新旧 API 删除、确认等待／取消、预检冲突、版本冲突刷新、不自动重试、刷新失败、业务 409、单个引用移除、原混合节点／日期交互、归档及草稿导航保护回归。业务 API 全部模拟，没有生产测试删除。
- 构建通过；既有大 chunk 提示仍在。统一预览 Vite 源码已包含新恢复逻辑。上述开发验证阶段未重启生产服务。

证据：

- `/tmp/task-node-removal-backend-20261113.log`
- `/tmp/task-node-removal-unit-20261113.log`
- `/tmp/task-node-removal-browser-20261113.log`
- `/tmp/task-node-removal-draft-browser-20261113.log`
- `/tmp/task-node-removal-build-20261113.log`
- 构建产物 `/tmp/task-node-removal-build-20261113/`

## 正式发布

用户本轮明确授权“部署”，发布完成时间为北京时间 2026-11-13 18:08:44（UTC 10:08:44）。从上批正式冻结包复制构建输入，只覆盖本批删除修复及相应测试；没有整体发布脏工作树，也没有重跑任何历史清理。

- 版本：`node-removal-20261113-v1`。
- 前端镜像：`sha256:dece7d0d7cd448665bb2a7d92e80e7142e796ef75819e33ee1a6b2ebe04e801d`。
- API／worker 镜像：`sha256:ce9c40aa12f2000a03509b1f32005bb780922210003c4ac5a7156bddba4d2048`。
- 备份及冻结包：`backups/apps/task-management/node-removal-release-20261113-ME9wVR/`。数据库 `task-management.dump` 已通过 `pg_restore --list`，附件 `task-management-uploads.tar.gz` 已验证，校验和见 `backup.sha256`。
- 冻结候选镜像通过 52 项相关 PostgreSQL 测试（含工作区锁并发）、475 项前端单测、Django check 与模型无迁移检查。候选静态页面和正式原入口各 7 条浏览器流程通过；全部业务 API 模拟，不写生产测试数据。
- 仅替换 `task-management-frontend`、`task-management-backend`、`task-management-timeline-worker`，三者 healthy；生产数据库和其他应用容器 ID／启动时间不变，原挂载与运行参数保持。
- 原入口 `https://oa.hzmaijie.com:4433/task-management/` 的 HTML、新旧哈希资源、缓存策略、API 健康及未登录鉴权通过；正式 API／worker 文件哈希与冻结包一致。保留上版静态资源以兼容已打开页面的懒加载。
- 证据：发布目录内 `frontend-unit.log`、`backend-release-tests.log`、`candidate-browser.log`、`published-browser.log`、`public-verification.log`、`task-containers-after.txt` 和 `deployment-completed.txt`。隔离测试数据库、提取资源的临时容器及候选前端容器均已清理。

回退基线为 `cycle-archive-20261113-v1`。发布脚本保留失败自动回退；人工回退使用同目录 `compose.base.yaml`、`compose.apps.yaml`、`rollback.override.yaml`，配合 `server.env.docker` 和项目名 `mj_program`，只恢复上述三个任务服务，先停止 worker，再恢复 API、worker、前端并核验健康。此批没有数据库变更，回退镜像不恢复或覆盖现有生产数据。前端旧镜像为 `sha256:198c1843e0dd3b5178c223f66401a7c009deb4336d761bba539c7f7e1877f805`，API／worker 旧镜像为 `sha256:6ca63ab53db94956017724a891c8c01c3aca1072bd8b0af08e4f5b2b5f6d7502`。
