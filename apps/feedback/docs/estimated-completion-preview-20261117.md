# 接收任务预计完成时间预览验证（2026-11-17）

预览验收完成后，已于 2026-11-17 16:00（北京时间）正式发布前后端并执行迁移 0034；
详见 [发布记录](estimated-completion-release-20261117.md)。
统一预览入口：https://oa.hzmaijie.com:4433/__preview/start?app=feedback 。
预览服务健康检查通过。交互测试使用工作区源码、独立浏览器上下文和 mock API；
未使用真实任务、未发送测试通知，未绕过预览登录或业务权限。

## 行为

- 点击“接受任务”弹出居中日期窗口，自动聚焦输入；预计完成时间必填，不默认选日期。
- 展示期望完成时间和实时预计延期天数：超过期望日期的日历天数，最小为 0；无期望日期时无法计算。
- 左侧“确认接收任务”，右侧“取消”；遮罩完整点击、Escape、关闭按钮和宿主关闭均保护已有草稿。
- 校验或网络失败保留输入；提交中锁定按钮和输入，禁止关闭和重复提交。
- 列表与详情新增只读预计完成时间、预计延期天数。历史任务为空，接受时间仍只在首次接受时写入。
- 接收时生成日期及延期摘要，存入流程记录和操作历史；期望日期变化时列表/详情的延期重新计算，历史保留当时快照。
- 本次按平台默认范围仅改桌面。手机及旧客户端未携带新字段的接受请求保持兼容；新表单携带字段时服务端严格校验。
- 新前端检测接口是否返回新增字段，旧正式后端不支持时禁止提交接收，以免预计日期被忽略；可预览填写及延期计算。

## 验证

后端：

```sh
.local/venvs/feedback/bin/python apps/feedback/backend/manage.py makemigrations --check --dry-run
.local/venvs/feedback/bin/python apps/feedback/backend/manage.py test feedback_api.test_estimated_completion.EstimatedCompletionTests feedback_api.tests feedback_api.test_notifications --noinput
```

133 项：128 通过，5 项因 SQLite 环境跳过 PostgreSQL 专项。
独立临时 PostgreSQL 17 容器中补跑 `feedback_api.test_estimated_completion` 和
`feedback_api.tests.FeedbackProcessPostgresTests`，8 项全部通过，包含两个并发接受请求只有一次成功、
失败事务回滚、只读字段、日期边界、期望日期冲突、迁移保留历史任务和原接受时间。
临时数据库使用 tmpfs，测试结束已移除容器，未连接正式数据库。

前端：

```sh
npm --prefix apps/feedback/frontend run build
node --test apps/feedback/frontend/tests/estimated-completion.browser.test.mjs
node --test --test-concurrency=1 apps/feedback/frontend/tests/accepted-time.browser.test.mjs apps/feedback/frontend/tests/portal-navigation.browser.test.mjs apps/feedback/frontend/tests/leader-intervention.browser.test.mjs
node --test packages/platform-ui/tests/backdrop-dismiss.browser.test.mjs
```

新流程覆盖 1440×960、1024×768 下居中、自动焦点、必填、按钮顺序、延期计算、Tab 循环、
遮罩跨界拖动、取消/关闭/Escape、草稿保留、503 重试、提交中锁定、保存后详情与列表、刷新、
旧后端阻止提交、历史任务无期望日期、390×844 手机原流程，以及嵌入宿主关闭的保留/放弃。
宿主“放弃修改”确认框曾被处理弹窗遮挡，现仅在桌面日期接收弹窗打开时提升宿主确认层级，并暂停底层弹窗交互。

共享遮罩的 8 个交互场景通过。
首次将多个应用浏览器套件并行运行时，两套既有测试在加载页面阶段超时；各自运行通过，最终按顺序回归，避免共用 Vite 缓存竞争。

全库 `node scripts/check-backdrop-dismiss.cjs` 未通过：
`apps/maijie-expense/frontend/src/components/expense/ExpenseAttachmentField.vue:133` 和
`ExpenseUploadZone.vue:106` 存在直接点击遮罩处理。它们不属于本次修改，未修改这些文件；
反馈应用的遮罩扫描未报告问题。本次复用既有弹窗，不修改共享遮罩逻辑。
`git diff --check -- apps/feedback` 通过。

截图（mock 任务）：

- `.codex-artifacts/feedback-estimated-completion/accept-1440.png`
- `.codex-artifacts/feedback-estimated-completion/accept-1024.png`

正式发布需同时发布本应用前后端并执行迁移 0034；发布前按平台要求在已挂载的新盘备份，
保留工作区其他任务的修改，不把当前整个工作树直接打包发布。
