# 任务卡片边框与配色发布

用户明确要求部署后，北京时间2026-11-27 17:35完成正式前端切换，17:43完成正式页面验收及收尾。版本为 `task-palette-20261127-v1`，镜像ID为 `sha256:4705681120932afb1ed36d296da1d639c1f91ef1680e2d99d501fb1ed3b33fa1`。

## 本次生效

- 所有桌面任务卡片四周边框视觉加厚为2px，额外1px向内绘制，保持原1px布局边框和内容几何；悬停伸展外框同步。
- 以用户要求回退到“刚加厚边框时”的配色为基线，仅继续将待开始底色调浅至 `#eff6ff`，已完成／已终止内部统一改为淡灰 `#f8fafc`，各自绿色／红色边框保持。
- 待接收浅橙、进行中蓝、完成待确认浅绿、终止待确认浅红、领导介入浅紫；统一蓝框和黄色内部方案已撤回，不在本次发布内容中。完整色值见 [阶段配色](task-stage-colors-2026-11-27.md)。
- 登记窗口底部仅保留居中的“提交登记”，原关闭及页面内草稿规则保持。
- 任务卡片“完成任务”简称“完成”，完成类绿色、终止类红色，常驻与悬停区一致；其余操作沿用现有颜色。

脑图、任务池、列表、详情及共用卡片同步；原生时间看板保持白卡灰边和阶段色表头。手机端保持原样。权限、阶段流转、业务数据及后端接口保持。

## 发布范围和验证

从上一正式版本 `task-process-20261127-v1` 的冻结源码构建，审定合入13个应用源码／测试文件；保留正式工作台与共享组件基线。仅重建任务前端，API、跨日worker及数据库容器保持原ID和启动时间，无迁移、历史初始化或真实业务测试写入。

生产构建使用统一入口 `scripts/frontend-release.py build --app task-management --env-file server.env.docker --source-root <冻结目录>`；候选准备和切换均通过生产配置预检。保留上版哈希资源供旧页面加载。

- 冻结前端632项单测、12项浮层边界检查、2项六表面九阶段颜色／动作／缩放检查通过。
- 候选及正式编译页面各19项卡片检查和1项完整公司／部门列表检查通过，覆盖配色、向内描边、日期与负责人编辑、悬停、处理窗、双窗、权限、冲突及草稿。浏览器业务API全部模拟／阻断，没有生产业务写入。
- 正式入口及55个静态资源哈希与候选一致，上版入口仍可读取且哈希匹配，受保护接口匿名请求被拒绝。正式配色截图已目视核对。
- 任务前端、API、worker及数据库均健康，重启次数为0；公网就绪接口返回 `ok=true, database=ok`。本机统一预览前端返回200，登录代理匿名访问返回302，原登录限制保持。
- 切换前155个已存在的非目标容器ID和启动时间保持，任务前端挂载保持；前端 `:server` 标签指向新版，本次临时候选容器已停止并移除。

验收过程中有两项需要保留的失败及复核记录：

1. 首次切换后的全容器集合比较失败，原因是其他会话并行发布原型系统时新增了 `prototype-release-093423-pg` 隔离验证容器。原155个非目标容器没有删除、重建或重启；核对创建脚本、原始前后快照及当前容器后完成补充审计，没有再次切换正式前端。见 `evidence/cutover-reconciliation.json`。
2. 正式卡片检查前两次在管理员人员选择框的Escape关闭处超时。诊断确认模拟事件时间戳早于Vue输入框监听器挂载时间，事件被Vue时间保护忽略；模拟时钟推进后原Escape正常关闭并归还焦点。仅在编译页面测试适配器中于自然聚焦后推进模拟时钟50ms，保留原单次Escape与所有行为断言，冻结源码、测试源文件及生产镜像未改。随后19项正式卡片检查全部通过。失败目录及时间戳证据保留，见 `evidence/keyboard-clock-diagnostic.json`。

验证边界：模拟浏览器验证没有替代真实用户审批或真实并发业务写入验收。本次未改后端，不重复执行数据库迁移或历史任务整理。

## 备份、证据和回退

发布目录为 `backups/apps/task-management/task-palette-release-20261127-9ALMSy/`，已确认实际落在 `/dev/sda` 的XFS文件系统，UUID为 `b6a8a116-d267-4755-b300-758729d7750b`。保留旧前端镜像、旧静态资源、冻结源码归档、数据库只读dump、私有运行配置、SHA256及完整验收证据；备份校验通过。

主要证据：`evidence/release-complete.json`、`cutover.json`、`cutover-reconciliation.json`、`candidate-verified.json`、`production-verified.json`、`production-assets.json`、`source-manifest.json`、`frozen-unit.tap`、`frozen-boundaries.tap`、`frozen-colours.tap`及`frontend-startup.log`。正式截图在 `card-browser/production/20261127T094159Z-b5w6k3wo/evidence/task-card-actions-9DuyzA/approved-production-palette.png`。

如需回退，持有 `.runtime/platform-app-mutation.lock`，使用本目录 `compose.base.yaml`、`compose.apps.yaml`、`previous.override.yaml`，显式指定平台根目录及 `server.env.docker`，仅对 `task-management-frontend` 执行 `up -d --no-deps --no-build --wait`，恢复前端 `task-process-20261127-v1`。后端和数据库不回退，不用数据库备份覆盖上线后的业务记录。后续修改继续先统一预览，用户明确要求后再正式部署。
