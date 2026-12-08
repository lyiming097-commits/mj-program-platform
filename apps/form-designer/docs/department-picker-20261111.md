# 部门组件下拉与搜索（2026-11-11）

状态：审批后端先按“仅更新审批后端，前端继续预览”完成更新。用户随后确认“发布吧”，部门组件前端已与打开速度优化于 2026-11-11 15:39（北京时间）正式发布，见 [发布记录](department-performance-release-20261111.md)。下文保留开发和后端更新阶段的验证记录。

## 行为

桌面端部门字段支持展开完整部门列表，按名称、部门编号、全拼和拼音首字母搜索；空部门保留，同名项通过组织路径及编号区分。复用平台选择器，支持键盘操作、清除、禁用、加载、失败重试和无匹配提示。

已覆盖设计器默认部门、流程条件比较值、设计器填写预览、首页/审批中心发起申请、审批任务编辑和数据记录编辑。草稿、提交预览、详情、数据列表搜索及 CSV 导出显示部门名称或路径。手机布局与原文本填写方式保留，增加对桌面新部门值的可读回显。

## 数据与权限

新增 `GET /api/form-designer/departments/directory`，通过现有 Auth 组织快照读取启用部门，沿用组织版本一致性、分页完整性和登录校验。普通登录用户可以读取；不返回主管配置、员工个人信息或权限设置，不从员工列表反推部门。

新选择保存 `{deptId, name, departmentPathText}`。服务端以 Auth 部门编号核验并规范名称/路径；已停用部门不能用于新的选择，历史记录及未改动的审批字段保留原快照。旧手填字符串继续兼容，不按名称猜测 ID。新流程条件按部门 ID 比较，旧名称条件保持原语义。

新前端发送 `X-Approval-Department-Values: reference` 请求结构化值；旧页面继续获得名称字符串。旧页面回传未修改的名称时，保留该字段原来绑定的 ID；同名部门不会通过全局名称查询重新绑定。只读字段仍在服务端校验，新旧客户端均不能越权修改。

## 验证

- TypeScript 与 Vite 生产构建通过；只有既有的大分块提示。
- 候选后端镜像 106 项测试通过，含登录、普通用户目录权限、空部门、同名部门、真实提交持久化、无效部门、审批编辑、只读字段、旧客户端及管理员记录编辑。
- 14 项浏览器检查全部通过，无跳过。覆盖 15 类组件桌面/390px 填写、文件上传下载、草稿恢复和真实数据库提交，并新增部门下拉、拼音/编号搜索、键盘、清除、错误重试、默认值、必填校验及旧文本详情检查。
- 浏览器使用隔离 API 和临时 PostgreSQL，身份及组织目录为测试夹具。未在生产创建新申请或修改原有测试流程，未修改权限。
- 本轮没有操作真实手机钉钉客户端。

证据：`.codex-artifacts/approval-department-20261111/` 的 `build.log`、`browser-final.log`、`department-dropdown.png`、`changes.patch` 和 `before/`；最终候选后端测试位于 `.runtime/approval-department-20261111/backend-candidate-test.log`。

## 后端候选与后续操作

`.runtime/approval-department-20261111/` 保留仅含 5 个业务文件的冻结源码、候选镜像、经 `pg_restore --list` 校验的数据库备份和私有运行/回滚配置。4 个既有业务文件的修改前源码已逐字节核对正在运行的生产后端；第 5 个文件为新增部门模块。无数据库迁移，不更新其他应用或前端。

已按用户确认执行：`python3 .runtime/approval-department-20261111/release_backend.py --apply`。脚本核对候选源码与运行状态、使用平台变更锁、执行健康检查和匿名访问拒绝校验，并确认其他容器未变化；失败回退。已补充正常登录用户的真实目录及统一预览联调。

回滚：`python3 .runtime/approval-department-20261111/release_backend.py --rollback`，拒绝覆盖之后的新版本。无需恢复数据库。

统一预览入口：https://oa.hzmaijie.com:4433/__preview/start?app=portal

## 已执行的后端更新与真实预览

- 新后端镜像：`sha256:7d1e8e4c48663365d050afdf4476898f8404c006b454ac5b440af2674bcd53d5`；健康检查通过。
- 正式前端仍为 `sha256:25eecfeb7d832731de8d6e47cfef32d7973963e7ce82ac36fafec71e2a77e990`，其他容器 ID、镜像均未改变。
- 使用已正常登录的刘毅明账号进入统一预览，真实部门目录返回 41 个部门，组织版本 5179。
- 在“测试申请”填写侧栏实测：展开全部部门、输入 `cpb` 与 `chan-pin bu` 均找到产品部，选择后正确显示名称与组织路径，无浏览器运行错误。未提交申请，未保存/发布表单配置。
- 真实截图与结果：`.codex-artifacts/approval-department-20261111/live-department-search.png`、`live-preview-result.json`、`live-directory.json`；部署记录见 `.runtime/approval-department-20261111/result.json`。
- 隔离测试 API、PostgreSQL 和网络已清理。
