# 售前字段与界面统一预览

> 本轮已于2026-11-18 15:35:29（上海时间）正式发布前后端，新增能力已上线。以下“尚未发布”描述为预览交付时状态，当前以[正式发布记录](ui-unification-release-2026-11-18.md)为准。

本轮按《售前项目管理平台-1.html》统一桌面售前界面，交付统一前端预览，未正式发布。入口：https://oa.hzmaijie.com:4433/__preview/start?app=after-sales-2 。沿用原登录、应用权限、CRM范围及审计。

## 已实现

- 删除桌面项目列表及摘要中的项目销售内容，保留项目类型、原CRM数据和旧条件的可清除说明；空分组按字段名展示。
- “项目预计交付时间”改为“启动时间止”，继续按CRM年月显示；桌面CSV保留原年月值。
- 局部主题统一系统中文字体、24px页面标题、20px详情标题、15px板块标题、14px正文与输入、13.5px表格、12.5px表头及按钮、12px辅助文字。蓝色为#1a6ee4，背景#f4f6fb，白色面板与浅灰边框。平台外壳和原手机界面保持原样。
- 选择条件失焦、刷新及返回后保留浅蓝背景、蓝色文字和边框；菜单保留勾选与键盘焦点。复用共享选择器，局部封装覆盖弹出菜单，未修改共享包。
- 项目详情三页签改为独立圆角按钮，选中蓝底白字，去除整行白底；保留键盘切换和未保存保护。
- 任务按原priority映射三档紧急程度：critical→非常紧急，urgent→紧急，normal/low→一般；项目紧急程度仍独立维护。任务表单仅保留一处紧急程度，项目任务、任务中心、列表、看板、筛选、排序及新版导出使用同一口径。
- 新增派生字段urgencyLevel及读写/筛选能力声明。普通保存不改写历史priority或urgency；明确修改时同步旧字段，并记录变更前后值。矛盾字段拒绝，沿用事务、权限及版本校验。历史审核及完成快照不回写。
- 桌面CSV显式使用exportProfile=presales-desktop-v2；项目删销售内容列并改名，任务仅保留三档紧急程度列。旧导出契约保留。响应头X-Presales-Export-Profile供前端验证旧后端兼容，避免下载错误口径。

## 预览限制

预览连接生产API。本轮后端能力尚未发布：新三档筛选/修改及新版CSV显示“未接入”；历史任务只读显示可从priority转换。完整后端已在临时PostgreSQL与模拟浏览器接口验证。不得将预览写入当作隔离测试；本次未写生产测试数据、未发送真实催办。

## 验证与证据

- 隔离PostgreSQL专项79项通过，包含旧低优先级、三档读写/筛选、互斥看板计数、统计、排序、CSV新旧契约、权限、并发版本、审核快照和审计；[日志](verification/ui-unification-2026-11-18/backend-postgresql.log)。数据库为network none + tmpfs临时容器，与生产卷及凭据隔离。
- 数据库模型未修改，makemigrations --check --dry-run返回No changes detected：[记录](verification/ui-unification-2026-11-18/migrations-check.log)。
- 项目管理和任务中心24项检查全部通过，在仅回环网络的独立命名空间运行模拟浏览器回归：[最终日志](verification/ui-unification-2026-11-18/browser-isolated.log)。覆盖1920/1440/1024、80%/100%/125%、390px手机入口、高亮与重置、旧条件、键盘/拖动、保存/取消/409保留输入、附件、看板、导出及权限能力回退。主机网络变化曾触发ERR_NETWORK_CHANGED，最终以隔离网络日志为准。
- 统计子页签、面积及金额原功能、草稿/回复、未保存保护、续期与身份变更14项通过：[兼容回归](verification/ui-unification-2026-11-18/compatibility-browser.log)。
- 相同模拟数据下读取修改前生产静态页及修改后构建产物对照，最终构建产物检查也验证下拉开关及日期菜单主题，十九节点坐标、112×104px尺寸、画布和详情区块顺序完全一致：[对照结果](verification/ui-unification-2026-11-18/layout-comparison.json)，[修改前](verification/ui-unification-2026-11-18/before/flow.png)，[修改后](verification/ui-unification-2026-11-18/after/flow.png)。删除字段后自然衔接，不重排栅格与流程。
- 显式server.env.docker配置预检及统一隔离源码构建通过：[构建日志](verification/ui-unification-2026-11-18/frontend-build.log)。使用上次正式发布冻结的共享包，未带入其他应用或共享包无关改动。现有体积提示及第三方PURE注释提示保留，不影响构建。
- 匿名访问统一预览返回401，登录门禁保留；正式前后端镜像及启动时间未变，健康状态正常：[入口记录](verification/ui-unification-2026-11-18/preview-status.json)。真实钉钉设备登录未做自动化代操作。

截图：[项目列表](verification/ui-unification-2026-11-18/after/projects.png)、[项目信息](verification/ui-unification-2026-11-18/after/info.png)、[任务详情](verification/ui-unification-2026-11-18/task-detail-1440.png)、[数据总览](verification/ui-unification-2026-11-18/statistics-overview-1440.png)、[产值统计](verification/ui-unification-2026-11-18/statistics-output-1440.png)。截图业务数据均来自模拟接口。

## 源码备份

备份位于backups/apps/after-sales-2/ui-unification-20261118-065508/，source.tar.gz及manifest.json保存修改前299个源码文件及SHA-256。写入前及构建前核验底层/dev/sda、XFS、UUID b6a8a116-d267-4755-b300-758729d7750b。候选源码与构建产物同样放在该新盘目录，未复制生产Secret。源码变化清单：[SHA-256清单](verification/ui-unification-2026-11-18/changed-source.json)。

总览：[验证结果](verification/ui-unification-2026-11-18/summary.json)。

本轮不执行部署、生产迁移、数据回填或历史快照改写；预览确认后再安排正式前后端发布。
