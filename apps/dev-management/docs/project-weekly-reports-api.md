# 项目周报接口

周报按项目、北京时间周一日期唯一。迁移 `0088_project_weekly_reports` 记录功能启用时间，只为启用当周建立周期，不生成更早的缺交历史。每周五17:30截止；周五截止后新建或首次开始的项目，从下一周开始催交。项目开始日期不早于创建时间；暂停、完成、尚未开始的项目不催交，仍允许维护周报。

## 权限和时间

所有接口使用现有登录／代理身份和项目范围。读取复用项目查看权限，提交、修改、删除和暂存附件复用 `request_can_edit_project`：项目管理人员及项目参与者沿用现有规则。服务端独立校验，前端 `canEdit` 仅用于显示入口。

`weeklyReport` 为列表、卡片、排期摘要及项目详情的轻量字段，不含正文或附件。包括 `weekStart`、`weekEnd`、`deadline`、`nextWeekAt`、`serverNow`、`required`、`status`、`reportId`、`revision`、`submittedAt`、`late`、`canEdit`。状态为 `pending / overdue / submitted / not_required`。未支持该字段、查询失败或周次已切换而尚未同步时，前端显示状态未知，不能推断已交。

前端以服务端时间加本地经过时长计算截止点，活动页面每60秒同步，截止、周次切换及恢复可见时同步。正文中的日期由北京时间格式显示。后续修改不改变首次提交时间；删除后首次提交时间清空，重新提交重新计时。

摘要的 `historicalMissingCount` 和 `oldestMissingWeekStart` 分别返回历史缺交周数及最早缺交周的周一日期。统计范围为本周以前应交且尚未提交的已记录周期，零缺交返回 `0` 和 `null`。列表批量查询摘要，周报接口的 `current` 在读取、补交和删除时返回相同字段。卡片仅在有缺交时显示独立提醒，点击后定位最早缺交周，有编辑权限可直接补交。历史提醒复用既有周期记录，无新增迁移。

## 项目接口

| 方法 | 路径 | 行为 |
| --- | --- | --- |
| GET | `/api/dev-management/projects/{projectId}/weekly-reports` | 标准分页，按周倒序，返回 `items / total / totalPages / current / firstWeekStart` |
| POST | 同上 | 指定周首次提交或删除后的重新提交，201 |
| PATCH | `…/weekly-reports/{id}` | 修改正文及完整附件列表，200 |
| DELETE | `…/weekly-reports/{id}` | 清空已交内容和附件关联，保留周期、修订和审计，200 |

POST / PATCH 请求示例：

```json
{
  "weekStart": "2026-11-23",
  "revision": 0,
  "content": "<p>本周完成情况和下周计划</p>",
  "attachmentIds": [],
  "sessionId": "58a7f3b0-5891-4eb2-982b-2d42c268e62f"
}
```

DELETE 携带 `weekStart / revision`；其余字段无需传入。编辑提交使用完整 `content / attachmentIds`，遗漏按空值处理。至少有有效正文、安全内嵌图片或一个成功上传的附件；脚本、事件属性和外部内嵌图片不会保存。拒绝未来周、启用前和项目创建前的周期。

写入返回 `{ ok, item, current }`。`item` 另外含项目ID、正文、附件、提交人、提交和修改时间、修订及迟交标记。事务锁以项目为粒度，同周唯一约束防止重复记录。并发修订返回409，前端保留输入并要求核对最新记录。网络中断后先查询结果，不能直接重复创建。

## 附件暂存与访问

沿用 `/api/dev-management/attachments` multipart 上传，增加：

```text
entityType = projectWeeklyReportDraft
entityId = 项目ID
file = 实际文件
metadata = {"weeklyReportDraft":{"weekStart":"2026-11-23","sessionId":"UUID"}}
```

暂存文件绑定项目、周期、会话、有效身份和实际代理人，24小时过期。上传成功只表示暂存；最终提交时原子关联，提交前不改变周报状态。提交仅接受当前报告原有关联或本会话新上传的有效附件，不能传入其他项目或任意业务的附件ID。

500MB单文件上限沿用现有配置；周报允许图片、视频、PDF、Word、Excel、PowerPoint、文本和ZIP扩展名。前后端均校验，大小以实际文件为准。预览和下载沿用现有鉴权和带宽控制，不返回真实存储路径，响应禁止缓存。已提交附件禁止通过通用附件接口改写或删除，必须通过周报修订更新。删除报告只删除该关联，没有其他引用时才在事务提交后清理文件。放弃草稿可删除暂存附件，过期清理提供兜底。

## 周期维护与迁移

新增四张表：`dev_project_weekly_report_policy`、`dev_project_weekly_reports`、`dev_project_weekly_report_attachments`、`dev_project_weekly_report_uploads`。既有业务表和附件内容无需迁移。

Celery `dev_management.maintain_weekly_reports` 每60秒进入现有 `dev_management_maintenance` 队列，通过现有内部维护令牌调用 `POST /internal/dev-management/weekly-reports/maintain`。不向worker分发数据库凭据。任务可幂等重跑，补齐周期、冻结截止资格及清理过期暂存。项目保存时在项目锁内同步变更前后状态，任务延迟不影响资格快照；GET不创建记录，截止提醒直接按服务端时间判断。

正式发布须同时发布后端、worker／beat、迁移及前端，按平台规范完成数据库、附件、镜像和配置备份。周报接口、前端、worker／beat及迁移0088于2026-11-27一同正式发布。

历史缺交摘要字段及卡片提醒于北京时间 2026-11-30 18:27:11 正式发布，无新增迁移。见[发布记录](releases/all-unpublished-release-20261130-101911.md)。
