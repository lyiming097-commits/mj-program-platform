# 备忘录独立入口（2026-11-12，已正式部署）

用户确认删除日历下的“我的任务／他人交办我的／我交办他人的”三个重复入口，将备忘录单独拿出；进一步确认“全部计划不再显示备忘录分支”。后续截图明确要求移除备忘录里的“其他视图（我创建的）／他人交办我的”，备忘录只放手动记录和整理的内容。

## 最终行为

- 日历下只保留“全部计划”和“备忘录”，两者显示各自未结束任务数量。数量按任务身份去重，不受分支收起影响。
- 全部计划展示固定备忘录之外的合集分支；备忘录展示固定 `defaultRole=memo` 下的手动内容，递归排除 `incoming`／`external-created` 自动收纳分支及其下级。按内部角色而非标题或任务来源判断；普通同名标签、手动整理的外来任务保留。空备忘录仍有入口和可新增的固定根，只有自动收纳时计数为 0。
- 只分开展示，底层仍共用原合集结构。任务 ID、本体／引用、分支关系、真实来源和权限不变；普通分支可跨入口剪切移动，固定备忘录根保持不可删除、改名、转换或移动。
- 日期与整周沿用原有每日安排规则，不重新筛选备忘录，不改跨日顺延和业务日期。
- 旧“我的任务／交办”入口记忆恢复为全部计划。全部计划与备忘录分别保存展开状态；刷新和脑图／时间看板切换恢复所选入口。
- 搜索定位到备忘录时打开该入口。任务详情从某入口跳到来源视图再返回时，保持原入口范围；同任务在另一入口的引用不会混入当前位置列表。目标权限撤销时仍恢复原入口并提示错误。
- 查看他人工作计划时，两入口均只读；没有增加查看或管理权限。
- 旧 API 的独立备忘录继续使用原命名空间写入；旧根级自动收纳不再拼入备忘录，保留实际 ID 与父级，不伪造跨命名空间移动能力。

沿用 `TaskCalendarNavigator` 原按钮、数量气泡和键盘导航，按平台及前端规范复用现有样式；没有新建另一套导航或筛选卡片。

## 实现范围

源文件：`TaskWorkspace.vue`、`TaskCalendarNavigator.vue`、`taskTodoTimelineDayPicker.js`、`taskPersonalTaskCounts.js`、`taskMindMapCollapseState.js`、`taskNodeLocations.js`、`taskPersonalFallback.js`。

独立入口实现不改后端；本次正式发布一并带上上一轮[任务池排除手动备忘录](task-pool-memo-2026-11-12.md)的后端规则，自动收纳继续入池的已确认例外保持。无迁移或生产数据初始化。

## 验证与证据

纯手动备忘录补充：31 项相关单测和 7 套浏览器流程通过，前端构建通过；日志 `/tmp/task-manual-memo-unit-20261112.log`、`/tmp/task-manual-memo-browser-20261112.log`、`/tmp/task-manual-memo-build-20261112.log`。覆盖两类自动分支隐藏、同名普通标签保留、手动外来任务保留、空备忘录、数量／搜索／时间看板、跨入口整枝移动与位置往返。业务 API 全部模拟，直接使用统一预览服务的前端源码验证，没有修改生产任务。源码没有删除任何收纳节点或任务，任务池继续按原资格显示。

查询抽屉补测通过：隐藏自动任务查不到，手动整理任务可正常查到；完整流程日志 `/tmp/task-manual-memo-query-20261112.log`。预览截图 `/tmp/unified-memo-browser-cjvj2u/populated-memo.png` 已查看，只呈现手动分支。

以下为独立入口初版验证记录（其中包含自动收纳的初版展示已由上述纯手动规则覆盖）：

- 44 项相关单元测试通过：入口投影、独立数量、稳定布局、旧数据兼容、折叠记忆、位置索引等。日志 `/tmp/task-separate-memo-unit-20261112.log`。
- 5 套浏览器流程通过：日历逐帧切换稳定性、整周、新旧备忘录新增／搜索／刷新、人员只读、连续新增。日志 `/tmp/task-separate-memo-browser-20261112.log`。切换时未重建日历，位置偏移 0px。
- 统一树跨入口剪切、拖动、多选、整枝保留、备忘录折叠／刷新、退休入口记忆恢复通过；5 种任务详情来源往返与撤权回退通过。日志 `/tmp/task-separate-memo-locations-20261112.log`；补充两入口都有同任务引用的最终定位日志 `/tmp/task-separate-memo-locations-final-20261112.log`。
- 只读代看补测包含备忘录入口，日志 `/tmp/task-separate-memo-readonly-20261112.log`。
- 原任务池直接保存与排队保存两套流程通过。首次并行运行的直接模式在来源菜单定位超时，无写请求或页面错误；原代码独立复跑通过。日志 `/tmp/task-separate-memo-pool-20261112.log`、`/tmp/task-separate-memo-pool-direct-20261112.log`。
- 前端构建成功，产物 `/tmp/task-separate-memo-build-20261112/`，日志同名 `.log`。
- 统一预览服务健康；通过其正在运行的任务前端执行模拟 API 浏览器完整流程成功，日志 `/tmp/task-separate-memo-preview-20261112.log`。截图 `/tmp/unified-memo-browser-SEDssT/populated-memo.png`、`unified-tree.png`、`separate-memo.png` 已查看。

全部浏览器流程拦截业务 API，使用独立浏览器上下文，没有向生产写测试数据。验证覆盖本轮关键调用链，不代表全系统所有历史测试已跑完；尚有以退休身份入口为目标的旧浏览器脚本，本轮未声称这些脚本通过。

## 发布状态

已于北京时间 2026-11-12 10:01:04 正式发布 `memo-entry-20261112-v1`。正式入口 `https://oa.hzmaijie.com:4433/task-management/`；统一预览继续运行，原授权和业务权限不变。

## 正式发布证据

- 冻结基线：`backups/apps/task-management/task-reminders-20261111-dUNCmK/build-context/`，与发布前实际运行镜像一致。仅替换 7 个前端业务文件、`task_pool.py` 及相关测试／文档；未夹带提醒框精简、文本脑图设置和删图弹窗等其他未发布内容。
- 发布目录：`backups/apps/task-management/memo-entry-20261112-oKtCzp/`。`release-files.json`、`source.sha256`、`source-and-build-inputs.tar.gz` 保存确切输入，发布过程中未修改工作树业务源码。
- 前端镜像：`mj_program/task-management-frontend:memo-entry-20261112-v1`，ID `sha256:e5a3f466f898ed4b8e9f752d12b580235f31ab353cfcbd092d4214b4045397c4`。
- API／worker 镜像：`mj_program/task-management-backend:memo-entry-20261112-v1`，ID `sha256:b50ea2aa110c2650f55114e7b8d0a36efc570ac0f7950e48bae5e9dc03b52009`。
- 冻结镜像验证：81 项前端单测、218 项隔离 PostgreSQL 回归通过；Django check／模型迁移检查通过，生产无需新增迁移。候选和正式静态资源各通过 14 套模拟 API 浏览器流程（两入口、纯手动备忘录、新旧数据、跨入口剪切／拖动、搜索／查询、位置往返、日历稳定性、只读代看、连续新增、原任务池两种保存模式和提醒）。正式浏览器结果 `published-browser.log`，截图 `/tmp/unified-memo-browser-yx3QqZ/`。未向生产写入测试任务。
- 备份：`task-management.dump` 经 `pg_restore --list` 验证，`task-management-uploads.tar.gz` 经目录读取验证，二者 SHA-256 校验通过；详见 `backup.sha256`。
- 上线验证：仅更换任务前端、API 和 worker，运行环境、挂载与配置保持；数据库和其他应用容器未重建。正式健康 200、未登录业务接口 401，前端静态文件及 API／worker 源码哈希一致，旧入口和异步资源继续可访问。`public-verification.log` 为完整证据，三服务均 healthy。
- 临时 PostgreSQL、候选资源提取容器和候选静态服务已清理；统一预览未停止。未运行全员整理、删除、迁移或数据初始化命令。

回退材料：同目录 `rollback.override.yaml` 指向 `task-reminders-20261111-v1`，`deploy.sh` 含发布验证失败自动恢复旧任务服务的流程。人工回退应持平台变更锁，沿用同目录两份 Compose 快照、`server.env.docker` 和 rollback override，仅替换这三个任务服务并复验健康；没有 schema 变更，不需要恢复数据库来回退代码。不得把恢复备份当作普通代码回退，避免覆盖上线后的正常业务数据。
