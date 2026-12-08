# 项目留言接口

项目留言独立于需求／产品留言，按项目保存。可查看项目的人可以发送文字留言；仅项目当前 `ownerUserId` 可以受理他人留言。应用管理员、系统管理员不因管理身份获得受理能力。完成项目或暂停项目不影响现有查看范围；项目删除后不再提供留言访问。

## 接口契约

| 方法 | 路径 | 行为 |
| --- | --- | --- |
| GET | `/api/dev-management/projects/{projectId}/comments` | 活动留言分页，最新在前，默认每页50条 |
| POST | 同上 | 发送 `{ "content": "文字留言" }`，成功201 |
| DELETE | `…/comments/{commentId}` | 留言者或当前有效系统管理员软删除，成功200 |
| POST | `…/comments/{commentId}/accept` | 当前负责人受理他人留言，重复受理幂等，成功200 |
| POST | `…/comments/{commentId}/acknowledge` | 留言者对已受理留言标记已知晓，当前负责人可以直接标记本人留言。重复请求幂等，成功200 |
| POST | `…/comments/{commentId}/complete` | 旧客户端确认完成并移出活动列表。当前项目负责人可直接完成自己的留言，其他留言须先受理。成功200 |

内容去除首尾空白后不能为空，最多2,000字；不支持附件、富文本或编辑。前端以纯文本显示，保留换行。查询响应禁止缓存，GET 不创建记录。

查询返回 `items / total / totalPages / commentCount / unacknowledgedCount / revision / canComment`。每条留言含 `id / projectId / content / authorUserId / authorName / createdAt / acceptors / acceptedByMe / status / isOwn / canAccept / canComplete / canDelete / acknowledgedAt / canAcknowledge`。受理人含有效人员 ID、姓名快照和受理时间。`status` 为 `pending` 或 `accepted`，`acknowledgedAt` 为知晓时间或 `null`，`canAcknowledge` 表示当前作者能否标记已知晓。

写入返回 `ok / item / commentCount / unacknowledgedCount / revision`。受理、知晓、完成及删除另返回 `changed / deleted`。项目普通列表、`include=cards`、排期摘要和详情附带 `commentSummary: { count, unacknowledgedCount, revision }`。项目卡片徽标显示 `unacknowledgedCount`，只计入尚未标记已知晓的活动留言。浮层总数、列表和分页包含已知晓的活动留言，负责人可查看知晓时间。修订标识在知晓或负责人交接时变化，卡片使用同一聚合规则批量返回。

## 授权与并发

所有接口执行 `project.view` 和项目范围校验。写入取得项目锁后重新校验查看权限、项目删除状态和负责人，再锁定留言。留言者可在受理后标记已知晓，当前负责人可直接标记本人留言。首次知晓写入产生 `acknowledge` 审计。负责人交接保留已有受理及知晓记录。作者无法受理自己的留言，当前负责人可以直接删除自己的留言。

代理操作以当前有效用户判断作者、负责人和系统管理员身份，分别记录有效人员与实际操作者。删除、完成保留原记录和受理记录，追加独立 `project_comment` 审计；不修改项目进度、节点、任务或周报。审计读取同样按项目可见范围过滤。

主要错误包括无能力 403、项目不存在或不可见 404、留言不存在或已移除 404、非当前负责人的作者尝试知晓或完成尚未受理的留言 409、空白或超长内容 400。前端失败保留草稿，提供手动重试。

## 迁移与发布边界

`0089_project_comments` 依赖 `0088_project_weekly_reports`，新增 `dev_project_comments`、`dev_project_comment_acceptances` 两张表及索引、唯一约束；不改历史需求留言，不生成历史项目留言。正式发布须按平台规范备份后执行迁移并同步发布后端和前端。

项目留言接口及迁移0089于2026-11-27正式发布。

`0092_project_comment_acknowledged_at` 为项目留言添加可空的知晓时间，历史数据无需回填。接口及迁移已于 2026-12-02 正式发布。统一预览对仍运行旧 API 的环境会提示该操作暂不可用。 [正式发布记录](releases/project-comment-acknowledgement-release-20261202.md)

负责人本人留言可直接知晓的规则已于 2026-12-02 正式发布，复用 `0092` 字段和现有接口。正式页面和统一预览均根据接口返回的 `canAcknowledge` 显示操作。见 [正式发布记录](releases/project-comment-self-acknowledge-release-20261202.md)。
