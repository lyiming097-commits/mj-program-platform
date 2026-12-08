> 2026-11-23 结构树、节点、需求、专属附件和项目关联运行时模块已移除；此前日志继续可查，展示标签及字段快照不依赖原业务模型。后续仅保留现有学校／内部项目业务和平台权限等有效操作的记录入口，不产生已移除模块的新日志。详见 [移除说明](structure-requirements-removal.md)。

# 管理端操作日志

2026-10-20，开发交付后按用户授权发布生产版本 `operation-audit-20261020-045510`。

桌面“系统设置”末尾增加“操作日志”，原默认页不变。仅本应用管理员可看，代理按有效人员权限授权；查看、编辑、校方和手机端不增加入口。页面在本 App 内适配开发管理的列表、筛选、集合差异及详情样式，复用平台抽屉与导航保护，不跨应用导入源码。

20 条/页，关键词和操作人输入防抖 300ms，支持类型、动作、日期、清空和刷新。URL 参数 `auditSearch,auditActor,auditObjectType,auditAction,auditCreatedFrom,auditCreatedTo,auditPage,auditAsOf,auditLog` 保留筛选、分页和详情；支持浏览器历史、Esc、焦点循环/归还。固定表头、撑满容器及分页上方横向滚动条与现有列表一致。

## 只读 API

- `GET /api/prototype-management/audit/`：聚合列表。
- `GET /api/prototype-management/audit/options/`：类型及动作选项。
- `GET /api/prototype-management/audit/{event_id}/`：详情。

每次独立校验应用管理员权限。`event_id` 为 `internal:<整数ID>` 或 `school:<源服务UUID>`。筛选 `search,actor,objectType,action,createdFrom,createdTo,page,pageSize,asOf`，日期为 Asia/Shanghai 自然日，非法区间 400。列表响应 `{items,total,page,pageSize,totalPages,asOf}`。详情包含对象、动作、来源、发生时间、有效人员及代理快照、请求 ID 和 `beforeValues,afterValues`。历史缺少明细时明确显示摘要，所有内容按安全文本渲染。无审计写入/删除/清空接口。

源日志经现有受信通道访问 `/api/internal/prototype-proposal/v1/audit/`，与本地 AuditLog 使用共同查询截止时间，按时间及稳定 ID 归并后取全局页，总数为同条件两源总数之和，不拼接两边当前页。上游故障整页报错，不返回伪完整结果。BFF 不重复记录源服务已经保存的学校变更，浏览器不直连源数据库。

## 记录与迁移

复用结构树、节点、封面与内容、需求及附件、项目结构树关联已有详细日志，新增本应用权限配置差异日志。与业务变更同事务，失败回滚，无实际变化不重复记录。学校源服务新增独立审计表、学校业务写入钩子及幂等历史回填，只向独立后台公开学校日志。

提议软删除由学校源服务同事务保存删除前后快照及来源、有效人员、代理操作者和请求标识，聚合日志沿既有通道可见，BFF 不重复保存。重复删除或失败回滚不增加成功日志；彻底删除项目后独立日志仍保留。提议软删除及同事务审计已按授权发布为 `proposal-soft-delete-20261020-085706`；下述操作日志初次发布记录保留，详见 [学校业务对接](school-integration.md#提议软删除)。

内部 `0015_auditlog_subject_name_snapshot` 增加有效人员姓名快照，不按当前人员信息伪造旧姓名；`0016_auditlog_idx_ps_audit_time_id` 增加全局排序索引，保留已有日志。开发库和本次授权发布的生产库均已应用。

## 验证与开发

内部隔离 PostgreSQL 62 项通过，源服务全量 260 项及最终定向 31 项通过。两端现有类型检查/构建、Django 检查/迁移一致性与源 OpenAPI 校验通过。浏览器使用模拟接口及隔离上下文，覆盖两档桌面/手机、权限、筛选/分页/URL历史、详情/键盘/焦点、失败/重试、慢响应隔离、权限撤销和刷新截止时间，无业务写入。

脚本、截图和报告在 `/tmp/prototype-audit-acceptance/`。热开发地址 `http://172.16.100.21:5197/prototype-management/settings/audit/`，沿用平台登录，开发 BFF 8004。完整源 API 字段、覆盖清单、历史限制与迁移说明见学校源工程 `/usr/local/mj_prototype_proposal/docs/账号与权限/管理端操作日志.md`。

## 生产发布

按用户授权已更新源后端、内部 BFF 和两端前端容器，应用增量迁移，版本为 `operation-audit-20261020-045510`。正式入口为 `http://172.16.100.21:18080/prototype-management/settings/audit/`，沿用平台登录和应用管理员授权。四个容器均 healthy，Django/迁移检查、页面及静态资源校验和无写入浏览器回归通过；数据库、网关、Auth、Portal 及清理 worker 未重启。

两端生产数据库和附件已备份并完成隔离恢复迁移，原业务表指纹一致。私有冻结源码、备份、发布与回退 Compose、汇总记录在学校源工程 `.runtime/deploy-operation-audit-20261020-045510/`；重建只指定对应应用服务并加 `--no-deps --no-build`，回退保留审计表字段及现有软删除/提议规则，不逆向迁移。后续标准发布前应使用该记录核对镜像，避免全局版本参数覆盖本次版本。详细验收和访问说明见学校源工程 `/usr/local/mj_prototype_proposal/docs/账号与权限/管理端操作日志.md`。
