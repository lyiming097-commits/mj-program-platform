> 2026-11-23 后续开发已支持不选部门、仅指定个人。部门或人员至少保留一项；源服务新增 `projects.0012`，仅应用开发库，生产未更新。见 [当前规则](personal-only-project-ownership.md)。

# 列表内维护项目归属范围

正常项目列表桌面的学校、部门和“待完善归属”可点击，打开共享 `PlatformDetailDrawer` 的 560px 居中变体。弹窗读取最新项目和 revision，使用原学校、部门多选及额外可见人员控件；学校账号、手机和项目回收站不增加入口。

待完善项目沿用现有编辑权限首次补充归属；学校一经绑定不可更换。已完善内部项目仅应用管理员可调整部门及个人名单，查看、编辑和自动查看身份只读。部门至少一个、个人名单可清空；保留历史停用人员展示及现有授权规则。

URL 使用 `ownership=<项目 UUID>`，保留列表筛选、分页与滚动。刷新重新读取已保存资料，不保存未提交选择；Esc、遮罩、取消和浏览器历史经过原未保存保护，提交期间禁止离开。关闭后归还原归属按钮的焦点；项目失去可见性后退回有效分页并聚焦列表刷新按钮。

BFF 沿用 `school/projects/{UUID}/` 与 `internal-prototypes/projects/{UUID}/` PATCH，仅转发 `revision` 与改变的 `school_id`、`department_ids`、`visible_platform_user_ids`。省略的负责人及其他资料保持原值，不新增端点或迁移。源服务事务内复核范围、权限及 revision，返回原有审计和 `access_lost` 回执；409 保留草稿，需明确重新加载核对。

新增接口回归位于 `backend/prototype_management_api/tests/test_project_ownership_proxy.py`，源服务完整接口、权限与验收说明位于 `/usr/local/mj_prototype_proposal/docs/项目与学校开放/可见范围与学校/列表内维护项目归属范围.md`。本次仅源码和开发环境交付，未重建生产容器。开发入口为 `http://172.16.100.21:5197/prototype-management/`，业务 API 使用已隔离开发服务。
