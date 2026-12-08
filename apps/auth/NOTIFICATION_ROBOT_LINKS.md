# 通知与迈杰小智联动

2026-11-08 15:11（北京时间）：经用户授权，完成正式部署及上线验证。没有向真实员工发送测试消息，没有重发历史通知。

2026-11-08 卡片排版调整：参照“我要提议”，卡片及聊天摘要标题改为“【通知】你有一条新的通知”，正文依次显示标题、分类、发布人、发布时间；设置到期日期时才显示到期日期，不展示“长期有效”占位行。底部仍为“查看通知”。本次排版调整先提供本地示意预览，尚未正式发布。

本次 8 项通知联动测试通过，并用模拟持久化与队列生成实际卡片参数，核对有到期日期和无到期日期两种内容。示意图位于 `.codex-artifacts/notification-card-layout/preview.png`，由实际消息 HTML 生成，具体字体与间距仍以钉钉客户端为准；未发送真实消息。

## 发布和发送

- 通知发布时，以已固定的分级接收名单向员工逐人发送迈杰小智私聊，部门与单独选择、不同等级重复人员仍只接收一条。包含确认并接受、普通和抄送人员。
- 操作卡片包含标题、分类、实际发布人、北京时间发布时间和到期日期；按钮“查看通知”链接到 `/?noticeId=<UUID>`。复用机器人已有 AppLink 转换，电脑钉钉使用工作台打开。
- 复用机器人消息批次、逐人结果、格式转换、队列及发送历史。每批最多 100 人，不限制通知总接收人数。来源为 `auth / auth-notifications`，业务编号为 `notification:<UUID>:<publicationRevision>`；同时记录有效身份与实际操作者。
- 批次和通知在同一事务中保存，提交后才入队。同一发布版本重复提交或撤回后直接恢复不重复发送；显式重新发布生成新版本并再次提醒。新版前端提交 `publicationRevision`，拒绝过期的重复重新发布请求。
- 通知发布权限决定系统通知的发送资格，不要求发布者另外获得人工机器人群发权限。发送任务再次检查通知仍有效、发布版本一致、收件人仍在通知名单及启用组织中。撤回、到期、删除和已被新版本替代的待发送任务不再发送。
- 配置缺失和队列失败保留已发布通知及逐人失败结果；通知详情展示排队、钉钉受理、失败、待核实人数及错误信息。管理员可继续使用机器人发送历史核对；钉钉受理不等于已阅读。

## 桌面首页链接

`GET /api/org/notices/unread?noticeId=<UUID>` 优先返回指定通知。只允许当前有效用户的接收记录，且通知必须已发布、未到期。其他待处理通知继续按原接收等级和时间顺序展示。

响应 `preferredStatus` 为 `available`、`completed`、`unavailable`；无定向请求时为空。已完成通知仍可查看原文，点击“查看下一条”不会重复写入确认。抄送关闭不记已读；普通通知关闭继续沿用暂停本次首页访问的规则。确认、关闭或确认链接不可用后移除 `noticeId`，保留其他参数和地址片段。

Auth 现有登录返回首页的流程不变。桌面门户用当前标签页的临时存储保存待打开通知 ID（有效期 30 分钟），重新登录后恢复 URL；成功初始化即清理，服务端依然按新登录身份校验接收权限。手机首页保持原行为，不新增通知弹窗。

## 预览和发布边界

统一前端预览入口：`https://oa.hzmaijie.com:4433/__preview/`。选择 Auth 检查后台、选择 Portal 检查首页。预览连接正式 API，保留原登录、业务权限和审计。正式后端现已支持机器人联动与定向查询；兼容旧接口时仍展示尚未上线提示，并沿用原首页待处理通知。

定向顺序已在统一预览服务的 Portal Vite 实例上用隔离浏览器、模拟 API 验证；截图：`.codex-artifacts/notification-links/target-first-1440.png`、`target-first-1024.png`。测试中的消息内容明确标为测试数据；原生钉钉渲染及真实消息投递尚未实测。

正式发布已更新 Auth 后端及机器人通知 worker、Auth 前端、Portal 前端。以当前线上后端镜像和已发布前端源码为基线，仅叠加本次三个后端文件、四个前端文件；保留工作树其他修改。原环境变量、Secret 和媒体挂载、网络地址、运行保护均已核对保留。其他平台容器及运行时 Compose、网关配置、应用注册表保持不变，没有新增数据库迁移。

发布记录：`.runtime/notification-robot-20261108-150115/`。Auth、Portal 数据库备份已通过 `pg_restore --list` 校验，旧镜像及定向回滚 Compose 保存在该目录。`result.json` 记录服务镜像及发布结果，`public-verification.json`、`production-readonly-verification.json` 记录公网和正式 PostgreSQL 的只读验证；文件含内部运维信息，不对外分发。

发布镜像中 77 项后端测试、41 项后台浏览器测试、22 项门户浏览器测试通过；上线后 16 项模拟 API 浏览器回归通过，公网 15 个页面和资源与运行镜像逐字节一致。Auth、Portal、网关及机器人专用发送队列就绪。数据库只读检查确认既有通知可被接收人优先查看、非接收人不可查看；未登录接口仍返回 401。发布前后通知机器人批次数均为 0，未补发历史通知。

## 验证

```bash
PYTHONPATH=packages/platform-backend DB_ENGINE=sqlite SQLITE_NAME=:memory: .local/venvs/auth-org-review/bin/python apps/auth/backend/manage.py test identity_api.tests.test_notification_robot identity_api.tests.test_notifications identity_api.tests.test_notification_recipient_levels identity_api.tests.test_robot_messages identity_api.tests.test_robot_messages_internal identity_api.tests.test_robot_message_types --noinput
PYTHONPATH=packages/platform-backend DB_ENGINE=sqlite SQLITE_NAME=:memory: .local/venvs/auth-org-review/bin/python apps/auth/backend/manage.py makemigrations --check --dry-run
node --test apps/portal/frontend/tests/notification-links.browser.test.mjs
node --test apps/portal/frontend/tests/notifications-reminder.browser.test.mjs apps/auth/frontend/tests/login-notification-isolation.browser.test.mjs
node --test apps/auth/frontend/tests/notifications-editor.browser.test.mjs
npm --prefix apps/auth/frontend run build
npm --prefix apps/portal/frontend run build
```

`NOTIFICATION_LINK_BASE_URL` 可指向统一预览服务正在运行的 Portal Vite 实例；浏览器测试拦截所有业务 API 和预览模块 API，不写正式数据。后端测试使用内存 SQLite 与模拟发送，不能替代真实 PostgreSQL 并发和钉钉客户端验收。
