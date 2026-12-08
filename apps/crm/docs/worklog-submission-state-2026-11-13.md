# 日志提交状态统一

状态：2026-11-13 14:27（北京时间），电脑版已正式部署，版本 `log-status-20261113`。

## 审查结果与修改

- `worklog-workbench_web.js` 原来仍返回 missing、draft、saved、submitted；前三种文字虽已改为“未提交”，样式仍有白色和黄色两套。现在只返回 pending、submitted。
- `CrmWorkLogRows_web.vue` 的未提交统一白底灰字，已提交保留蓝色。“上报给我”的待审阅/已阅是阅读状态，保留原交互和颜色，使用独立样式名称。
- `CrmVisitManagement_web.vue` 原来另行根据记录 ID 判断草稿并显示黄色。现在调用统一状态函数；不改未来日期、休息日记录显示及整格打开行为。
- `CrmHome_web.vue` 移除 draft/missing 分支，复用统一函数。首页既有未提交提醒按钮颜色保留，空白与保存过的日志完全一致。
- `CrmWorkLogDrawer_web.vue` 桌面页脚只有“未提交／已提交”，保存成功提示为“工作日志已保存”；保存不提交，失败不变更状态，提交成功后才显示评论。用 `desktopLayout` 隔离，手机提示及交互不变。
- 真实 `submitted: false` 不再被旧 `saved: true` 或旧审阅阶段覆盖。后端详情和月度摘要的 `submitted` 来自 `submitted_at`；旧 summary 的 `saved` 同样表示提交时间存在，并非草稿保存。仅当缺少新字段时读取旧别名，没有修改后端或数据结构。
- `CrmWorkLogManagement_web.vue` 的筛选、个人待交数、团队完成率和首页待办均复用上述函数。休息日、无考勤、不考勤的免交规则不变，自愿保存日志仍可查看但不生成欠交任务。
- 旧 `CrmWorkLogTeamReview_web.vue` 没有当前源码调用入口；当前详情中的 `CrmWorkLogAttendance_web.vue` 以 `evidence-only` 使用，不显示旧审阅状态标签。本次未改旧审批数据或手机端。

## 验证

业务接口均使用隔离模拟，不向生产写入数据。

- `node --test tests/worklog-workbench.test.mjs tests/crm-home.test.mjs`：12 项通过，覆盖空白/部分/完整保存、明确 false 与旧字段冲突、提交率、休息日和免考勤。
- `node --test tests/worklog-page.browser.test.mjs`：9 个场景通过，含 1440/1024、未提交文字/背景/文字颜色/边框一致、筛选与统计、上报阅读、错误重试、免交日志保留。
- `node --test --test-name-pattern='月历城市取首次上班卡' tests/visit-attendance-summary.browser.test.mjs`：通过，检查保存过与空白日志同样式、已提交蓝色、未来日期无气泡、1440/1024 及打开详情。
- `node --test --test-name-pattern='新建和保存始终' tests/worklog.browser.test.mjs`：通过，覆盖保存仍未提交、提交失败状态不变、重试成功变为已提交并显示评论，以及 390px 手机保存保持原样。
- `node --test tests/crm-home.browser.test.mjs`：候选构建下普通销售、主管、免考勤、受限权限、手机入口五个场景通过；新增断言确保首页仅用 pending 状态。
- `npm run build -- --outDir /usr/local/mj_program_platform/.codex-artifacts/crm-worklog-submission-20261113/dist`：通过；保留既有大分块提示。
- 本地预览返回 200，实际提供的新状态模块仅有 pending/submitted；统一预览入口返回 200。

首轮 Vite 冷启动发生加载超时，同源码复跑后工作台和月历通过。曾尝试旧的大型详情套件，其断言仍查找已移除的旧展开按钮；停止该无关套件并将本次保存/提交场景提为独立测试，不将旧套件声称为全量通过。相关桌面保存提示断言已同步，手机断言保留。

截图与构建：`.codex-artifacts/crm-worklog-submission-20261113/`，已查看列表及月历截图。该目录为测试产物，不是生产回滚备份。

## 正式发布

以 `detail-unification-20261113` 正式源码与镜像为基线，仅叠加上述 5 个前端文件，完整目录比较确认没有其他源码变化。共享组件和手机源码采用正式基线，不包含工作区其他修改。前端镜像为 `sha256:5f7df956267e9c5038b65861d88c6be9153b2639643287d70e3971982f17921d`。

待发布构建及正式地址分别运行首页与日志登记集成，两轮均 10 项（含套件容器）通过，覆盖 2560/1440/1024/390。正式资源 122 个逐个匹配；前后端、数据库 healthy，Auth ready，匿名业务 API 401。后端和数据库容器未重建，没有迁移或业务数据回写。上线日志未见前端服务错误。

数据库备份经 `pg_restore --list` 验证，旧前端镜像、前后版本源码归档与哈希均保存在 `backups/apps/crm/log-status-20261113/`，写入前验证新盘 XFS UUID。发布脚本持有平台操作锁，失败自动恢复旧前端镜像。证据及仅当前版本可用的回退入口见 `.codex-artifacts/crm-log-status-release-20261113/release.md`。
