# 项目范围功能需求管理

所有路径相对 `/api/dev-management`。沿用平台身份和代理身份，先裁剪项目可见范围，再独立校验目标项目管理权限。负责人、显式成员、任务自动参与者及既有主管继承范围均可操作，不授予全局需求创建或其他项目管理权限。没有数据库字段或迁移。

## 创建并关联

- `POST /projects/{id}/requirements/create`：硬件需求。
- `POST /projects/{id}/software-defects/create`：软件需求。

请求复用普通需求创建字段：`title`、`requirementType`（软件使用 `defectType`）、`priority`、`devYear`、`devMonth`、`summary`、`acceptance` 及原有可选字段。执行月份继续允许待规划（`devYear=null, devMonth=null`）。产品必须是目标项目当前集合中的一个具体有效产品：档案产品使用 `productSource=archive, productScopeLevel=product, productArchiveId`；自定义产品使用 `productSource=custom, productScopeLevel=customProduct, customScopeNodeId`。不允许选择目录、越界产品、停用／已删除产品，或通过硬件入口隐式创建软件需求。继续沿用档案关联的类型分类规则及实时产品校验。

客户端不得指定 `stage`。创建后按项目状态设置：进行中→`开发中`、`暂停`→`暂停`、`已完成`→`已完成`；暂停在创建提示中显示“已暂停”。创建和普通关联（`isConversion=false`）在同一事务内完成，失败全部回滚，包括附件关系及审计。后续状态同步和解除关联继续使用现有规则。

成功返回 `201`：

```json
{"ok": true, "item": {"id": 123, "title": "新增能力", "stage": "开发中"}, "project": {"id": 1, "requirements": [], "softwareDefects": []}}
```

`item` 使用现有需求详情序列化，`project` 使用更新后的完整项目详情序列化；示例省略其余字段。普通 `/requirements`、`/software-defects` 创建权限、默认未排期阶段及分类行为保持不变。

## 追加及解除关联

`POST /projects/{id}/requirements` 请求 `{requirementIds: [...], mode: "append"}`；软件接口为 `/software-defects`，字段为 `softwareDefectIds`。项目锁内读取当前关系并按 ID 合并去重，避免客户端读取后替换覆盖其他关联；保留已有普通／正式承接类型，不重复写入。候选仍按原权限、硬件审核状态和软件产品范围校验。默认 `mode=replace`，兼容旧客户端的替换行为；非法模式返回 400。两者返回原完整项目详情。

单条取消仍使用 `DELETE /projects/{id}/requirements/{requirementId}` 或 `/software-defects/{defectId}`。仅解除当前项目关系，不删除需求。存在其他项目时重新汇总阶段；最后一条普通关联解除后保留阶段，最后一条正式承接解除后回到排期中。

## 管理配置与前端刷新

现有两类关联 GET 接口可传 `includeManagement=true`。默认返回保持不变；选用时增加 `management`：

```json
{"items": [], "management": {"canManage": true, "stage": "开发中", "createProducts": []}}
```

`createProducts` 仅包含该接口需求类型对应的项目有效产品，使用已有项目产品字段。无管理权限时为空；目录状态不明确时返回 `management.error`，前端显示重试，不将未知产品当作可用。读取使用批量分类与目录快照，提交再次实时校验。旧后端没有此字段时，预览在操作栏下方合并提示“新建及新增关联暂不可用，已有需求仍可取消关联”，禁用创建及追加关联；取消已有硬件／软件关联继续依据项目管理权限使用原单条 DELETE 接口，不受创建配置缺失影响。服务端明确返回 `management.canManage=false` 时，对应类型不提供取消入口。

前端成功后使用响应项目更新弹窗、卡片及已加载详情，通过现有项目和需求变更事件通知其他已加载页面。提交锁定，失败保留草稿；连接中断、服务异常或返回结构不明确时要求刷新核对，不自动再次创建。关闭、项目切换、身份变化均阻止旧响应回填；未保存内容由现有离开确认和 `beforeunload` 保护。

常见拒绝：403 `PROJECT_MANAGEMENT_FORBIDDEN`／`PROJECT_REQUIREMENT_PRODUCT_OUT_OF_SCOPE`；400 `PROJECT_REQUIREMENT_PRODUCT_REQUIRED`；409 `PROJECT_REQUIREMENT_PRODUCT_TYPE_MISMATCH`，或原有产品失效、目录不可用及字段校验错误。超出项目可见范围继续返回 404／入口权限不足返回 403。

验证使用隔离数据库和模拟 API，不修改生产数据。正式发布前统一预览仍连接旧生产后端，完整新建与追加管理需配套发布前后端。
