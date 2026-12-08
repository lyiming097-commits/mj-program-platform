# 资料上传人及成功上传记录

状态：2026-11-27 已正式发布后端及迁移0090。覆盖产品档案、自定义产品的生产／开发资料；需求、任务、成果及周报入口保留原行为。

## 上传人

文件条目、附件、版本附件统一提供 `uploadedBy`（有效身份用户 ID）、`uploadedByName`（服务端姓名快照）。目录不具有上传人；无法确认历史姓名时前端显示“未知上传人”。复制、移动、重命名保持原附件上传人；替换后展示新附件上传人。

姓名由服务端身份生成，客户端不能修改。代理上传保存被代理身份为上传人，并在成功记录及既有审计中保存实际操作者；普通资料读取接口不额外返回实际代理操作者信息。

## 成功历史查询

`GET /api/dev-management/material-upload-records`

| 参数 | 说明 |
| --- | --- |
| `productSource` | `archive`（兼容默认）或 `custom` |
| `productArchiveId`／`customProductId` | 与来源对应的正整数；禁止混合产品作用域 |
| `materialArea` | `production` 或 `development`；桌面请求显式传入 |
| `page`、`pageSize` | 沿用 DomainPagination；页面每页 20 条 |

返回 `items`、`total`、`page`、`pageSize`、`totalPages`，按 `uploadedAt DESC, id DESC` 排序，响应 `Cache-Control: private, no-store`。单条字段：

- `id`／`uploadRecordId`、产品来源及产品 ID、`materialArea`。
- `collectionId`、`branchId`、`fileId`、`attachmentId`，其中已永久清理的关联可为空。
- `fileName`、`targetName`、`targetPath`、`contentType`、`size`：上传成功时的快照。
- `uploadedBy`、`uploadedByName`、`uploadedAt`、`status: succeeded`。
- `operationId`：新文件上传操作 UUID，用于响应丢失／取消后与服务端成功结果去重；旧兼容上传可为空。
- `available`、`contentStatus: available|removed`；只有当前文件仍有效、未替换／删除／过期时提供认证的 `previewUrl`、`downloadUrl`。不返回原始存储键及文件存储地址。

读取逐项复用主干、资料夹、产品及共享附件授权。管理配置身份和系统管理身份不绕过受管项的独立内容名单。撤权在下一次请求生效；共享附件的其他受限引用同样阻止记录泄漏，文件删除也不绕过原受管内容名单。默认项移动资料区后，查询使用其当前所属资料区，原上传路径快照保持不变。

## 写入与幂等

成功记录没有独立公共写接口。文件保存、关联、审计和记录在原上传事务中一起提交，失败整笔回滚。复制、移动、重命名、关联已有附件、跳过及单独建立空目录均不产生上传历史。

- `POST /development-materials/files`：沿用工作区 UUID `operationId` 和修订校验，成功响应增加 `uploadRecordId`；重试返回原成功回执。
- `POST /attachments`，`entityType=version`：接受可选 UUID `operationId`，按版本＋有效上传身份＋操作 UUID 去重；版本行锁串行化并发重试。重试文件名、大小或校验和不符，或原附件已删除时，返回 `409 / MATERIAL_UPLOAD_OPERATION_CONFLICT`，提示刷新核对。
- 兼容 `entityType=developmentMaterialFolder` 的真实上传也创建成功记录；原附件关联不创建。
- 附件响应增加 `uploadRecordId`，其他业务上传为 `null`，不改变原上传契约及500MB限制。

后续删除／替换文件不会删除成功记录。记录引用使用可空外键及 `SET_NULL` 保留快照；用户清理本次任务不触碰服务端历史。

## 面板与浏览器状态

当前产品及资料区只有一个底部共用面板，合并服务端成功历史与临时任务，按记录 ID／操作 UUID 去重。失败、取消、跳过仅保留本次队列；刷新只恢复服务端成功记录，不恢复文件传输。

默认折叠；新批次展开，同批次的进度及重试尊重手动隐藏。折叠、展开和隐藏偏好按用户、代理身份、产品和资料区保存在本浏览器；登录会话更新不丢偏好。标题工具栏“上传记录”常驻，显示当前进行中数量，隐藏后可重开。清理本次任务只移除已结束任务；隐藏／折叠不取消上传。显示中的面板每60秒刷新成功历史，原上传、提交及离开保护仍生效。

404／405 明确显示“成功上传记录需要配套后端发布，当前暂不可读取”，其他错误提供重试；不返回假成功或伪造历史。

## 迁移0090

`0090_material_upload_records` 依赖 `0089_project_comments`：新增附件上传人姓名快照、版本附件保留快照、成功记录表及产品时间索引。已有文件仅从能够确认其上传人身份的审计中补充姓名，并为现有版本附件保存对应上传人；不把代理操作者姓名写到被代理人名下，不补造历史上传过程。不改变附件内容、存储键、时间、原关联、业务权限和历史审计。

已在隔离 PostgreSQL 验证从0089升级到0090、历史姓名及未知姓名、代理隔离、原文件和版本关联保留。生产执行前仍需按正式发布流程备份、迁移与验收；直接回退0090会移除新增记录表及字段，已有成功历史应先备份，完整回滚使用配套数据库备份和旧镜像。
