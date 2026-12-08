# 内部发起提议：源码交付与发布清单

## 本次能力

平台原型管理的桌面「校方提议」提供新增入口，以及全部、我提交的、待我确认、我负责的范围。项目详情「我要提议」默认最新已发布版本，版本表可针对指定已发布版本提议。项目、已发布版本、标题、详情必填；学校和接收负责人只读，接收方由业务服务确定。

新增表单使用平台详情抽屉、搜索选择器、富文本编辑器和图片预览弹窗。截图、视频及粘贴的正文图片通过既有 multipart 协议提交。成功后打开新提议详情；从项目发起时保留原项目、页签、搜索与分页。表单关闭、历史导航和平台离开操作沿用未保存及提交忙碌保护。父项目抽屉在新增和预览期间暂停交互。

内部发起后，本校可查看内容和附件；内部负责人处理，原内部提交人确认或填写继续处理说明。按钮同时要求 edit/admin 和 `session/` 返回的业务用户 UUID 等于 `created_by_id`。后端仍独立校验，不使用平台 ID 字符串或浏览器伪造字段代替业务身份。

受理仅允许提议当前负责人集合中的任一成员操作，同时要求 edit/admin；应用管理员和系统管理员均无越权受理入口。以提议的 `assignees` 集合和 `session/` 的业务 UUID 比较，单值 `assigned_to_id` 仅为兼容快照，转交后新负责人接收，项目负责人变更不改变已有提议。未分配记录必须先分配；服务端事务锁内重新检查，过期页面受理返回 403，保留现场并提供「刷新提议」。重复受理返回 409。转交、提交结果和原提交人确认权限沿用现状。

手机入口和已有布局不变。

## URL 和接口契约

新增入口使用独立参数：

- `proposal_mode=new`
- `proposal_project=<项目 UUID>`
- `proposal_version=<已发布版本 UUID>`

示例：`/prototype-management/?project=<UUID>&tab=versions&proposal_mode=new&proposal_project=<UUID>&proposal_version=<UUID>`。

这些参数不参与主列表查询，也不占用项目版本的 compose/version_edit 参数。刷新和历史可恢复入口及关联记录，未提交草稿不写 URL。

复用 `POST /api/prototype-management/school/proposals/`、`session/`、详情、accept、confirm 和 reopen。受理操作复用 BFF 路由和认证方案；源服务 accept 收紧为仅当前负责人集合成员。多负责人字段及关系表按源工程当前实现交付。源服务继续校验学校、版本、项目负责人、附件归属与状态流转，保留有效平台身份及代理操作者审计。

## 正式环境固定镜像变更清单

本次交付不执行正式部署。正式发布时：

1. 冻结源后端、本 App 前端与共享组件、独立前端源码；执行后端权限测试、两端类型检查和生产构建，记录源码及产物 SHA-256。
2. 使用唯一固定标签（建议本批次 `owner-accept-20261015-01`）构建三个镜像，发布登记实际镜像 ID/registry digest。完整命令、目标容器及发布顺序见[源工程发布清单](/usr/local/mj_prototype_proposal/docs/提议与标注/提交与处理/提议当前负责人受理交付与发布.md)。此处标签为发布构建约定，本次未构建或推送容器镜像。
3. 本次需替换源后端 `mj-prototype-proposal-dev-backend-1`、内部前端 `mj_prototype_management_frontend`、独立前端 `mj-prototype-proposal-dev-frontend-1` 三个镜像。BFF 无业务实现变更，保留现有镜像。受理校验自身不新增迁移；当前多负责人方案的 `projects.0004` 与 `proposals.0004` 迁移须按源工程清单应用，不重置数据，不修改网关或 Auth。
4. 授权发布时先按源工程清单应用多负责人关系表迁移并更新源后端，使旧页面立即受到服务端约束，再更新两个前端。发布前记录当前镜像、digest 和容器配置；发布后核验静态文件/后端源码哈希和健康，用授权测试身份核验负责人、非负责人、未分配及过期页面。
5. 若需回退前端，可恢复其旧固定镜像；源后端必须保留本次负责人校验，不能回退到允许其他管理员受理或自动认领的旧实现。保留数据库及附件卷，已有记录继续存在。

本次相关文件：`frontend/src/school/ProposalForm.vue`、`SchoolWorkspace.vue`、`ProjectDrawer.vue`、`ProposalDrawer.vue`、`api.js`、`contracts.ts`、`school.css`，以及 BFF 和源服务相关测试。其他工作树修改应按各自任务记录评审，不合并为本次变更。

负责人受理收紧的增量为源 `apps/proposals/services.py`、相关 DRF 测试、本 App `school/ProposalDrawer.vue`、BFF 错误透传测试，以及独立前端 `components/ProposalDrawer.vue`。BFF 继续原样透传源服务 403 和 409。

## 隔离验收

临时验收使用专属 PostgreSQL 数据库、文件目录、后端容器及本地 Vite 端口，身份服务使用隔离测试桩。BFF 转发、源业务请求、数据库及附件写入为真实调用，不对正式系统写入验收业务数据。详细脚本、截图、报告位于 `/tmp/internal-proposal-acceptance/`。这是测试环境，不是对正式钉钉认证的端到端验收。

本次负责人受理权限的独立报告、脚本及截图保存在 `/tmp/proposal-owner-acceptance/`，与上次内部提议功能验收记录分开保存。
