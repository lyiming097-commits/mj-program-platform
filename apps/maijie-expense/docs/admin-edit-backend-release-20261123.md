# 管理员审核编辑后端发布与基本信息进一步精简

发布时间：2026-11-23 14:31:07（北京时间）。

用户反馈刘毅明管理员仍无法编辑。只读核验确认账号实际拥有报销 `admin`，截图单据 `BX2026111277F6C5` 有 39 条费用、状态 approving，旧后端返回 `canAmend=false`。本次发布管理员编辑例外的配套后端；正式前端未发布，界面调整继续在统一预览。

## 后端范围与验证

- 从运行中的生产后端提取源码，只替换 `access.py`、`claim_amendments.py`、`item_amendments.py`，附带两个相关测试文件。其他代码（包括工作区其他识别改动）未进入本次候选镜像；无模型和迁移变化。
- 有效管理员可在审批、财务审核、付款确认的未付款单据中修改基本信息与费用，编辑能力与签署能力独立。普通用户锁定、代理权限、版本／节点／轮次检查、幂等和审计沿用已验证实现。
- 候选镜像不挂载工作区源码，在独立 internal 网络及临时 PostgreSQL 上通过 166 项测试、Django check、迁移检查。
- 备份数据库、附件、旧源码及旧镜像，并核对可读性和 SHA-256；持平台变更锁只重建报销后端。公开健康检查 200、未登录访问 401，部署源码逐文件哈希匹配，生产迁移检查通过。其他容器和运行配置保持原值。
- 上线后按实际组织目录及报销角色、无附加超级管理员标记，在数据库只读事务内核验：刘毅明 `canAmend=true`、`approvalBasicEditVersion=1`；单据仍为 39 条费用、revision 20。未写入生产单据。

旧镜像：`sha256:e976a265f731c3680669eddf9ec51e7cc265069edeb700c1590aa0a15deb284f`。

新镜像：`sha256:c31cd311ddead90f40efadbc52d1186520d929619df7f8964e7854455f2a7e41`，标签 `mj_program/maijie-expense-backend:admin-edit-20261123-062653`。

## 预览布局

查看与编辑共享 `expenseBasicInfo.css`，宽内容区七个短字段同排一行，事由和备注下一行，日期／天数／现金科目按内容限制宽度。边距 8px、行距 6px，去除查看值额外上下间距。窄窗口自动回排，手机样式保留。

显式 `server.env.docker` 配置验证构建通过。浏览器使用模拟业务请求验证 2560／1920／1440／1024／390：宽屏查看区 98px（上一版同类样例 168px），1440／1024 为 142px；无横向溢出，管理员无当前签署权时可保存基本信息、行内费用与详情，后端明确拒绝优先、未保存保护及分组菜单顺序均通过。

证据目录：`backups/apps/maijie-expense/admin-edit-spacing-20261123-062653/`。底层 `/dev/sda` XFS，UUID `b6a8a116-d267-4755-b300-758729d7750b`。含 `ui.patch`、截图、候选测试日志、`backend-published.json`、`admin-access-verification.log`、校验清单及 `rollback.private.json`；私有 Compose 包含运行密钥，不应对外展示。

正式前端及 Portal 路径仍为 2026-11-20 submission-lock 版。新布局与独立管理员编辑入口通过 [统一预览](https://oa.hzmaijie.com:4433/__preview/start?app=maijie-expense) 查看，保存当前内容后刷新并重新打开单据即可使用。
