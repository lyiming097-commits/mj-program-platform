# 审批中心正式前端发布（2026-11-10）

用户完成统一预览验收并明确回复“采用这版吧”后，正式发布 Portal 和 form-designer 前端。正式首页：<https://oa.hzmaijie.com:4433/__preview/exit>，该入口清除预览标记后返回首页，保留平台登录。

## 生效范围

- 桌面首页保留原布局及“待我处理／我创建的／我已处理／抄送我的”标签，采用已验收的紧凑申请列表；申请在当前页右侧半屏打开，只执行一次展开动画。
- “发起审批”位于待办区域与产品管理等应用分类之间，保留空分组。统一入口为“内部管理 → 审批中心”，编辑时使用“流程表单”标签。
- 正式注册 `form-designer`，显示名称“审批中心”，`portal.visible=true`；统一预览移除其 `pendingApps` 标记，保留原预览访问资格。
- 手机继续使用原首页和审批入口。业务权限、代理身份及操作审计沿用原规则；本次未更新审批后端镜像或数据库结构。

## 镜像和备份

发布证据目录：`.runtime/approval-frontend-release-20261110-091851/`。候选源码冻结在 `source/`，生产资源由该目录构建；`source-manifest.json` 记录源码摘要。

| 服务 | 正式镜像 SHA256 |
| --- | --- |
| Portal 前端 | `c40f4420d9e9edd4586d1ca059d45123b8624212f3419150af727dbe71108cc7` |
| 审批前端 | `76fac44981a3220b6bc7546314ae9d627a18e7e8f80d117f095831a0a8b26614` |
| 审批后端（沿用） | `7ce98d79cd66d9314036d32b5aab105116035ce528a9bc95315bba2ffc931572` |

两个前端保留版本标签 `approval-release-20261110-091851`，并更新各自的 `server` 标签。此前 Portal 镜像为 `sha256:4575271342064c1c50db65dfd3b86a3f9c98da28eb8466397ac19c706642e2e2`，已保留。

`previous/` 保存原运行配置、应用清单及两个 PostgreSQL 自定义格式备份。`portal-before.dump` 为 36,013 字节，`approval-before.dump` 为 26,237 字节；均通过 `pg_restore --list` 验证，摘要见 `prepared.json`。数据库备份与私有 Compose 文件仅保存在服务器运行目录，不进入源码交付。

## 验证

- 两个冻结前端生产构建通过；`built-browser.log` 记录 16 项生产构建浏览器检查通过。
- 正式首页、审批入口及入口 JS/CSS 与冻结产物逐一匹配；网关、Portal 与审批前端、审批 API 健康正常。
- 未登录请求人员目录和 Portal 模块接口返回 401；通过 Portal 容器内只读查询确认审批模块已注册且路径为 `/form-designer/`，不放开接口访问。
- `public-browser-final.log`：正式网址 16 项浏览器检查全部通过，包括 1440／1024px 半屏查看、单次动画、错误重试、未保存意见保护、流程表单标签、关闭焦点恢复及手机行为。浏览器使用隔离模拟 API，未创建或处理生产审批记录。
- `python3 scripts/appctl.py check --skip-secrets`：22 个应用清单及运行模型通过；该命令未校验本机 Secret。
- 统一预览服务重启后 `/__preview/health` 返回 200。

最终成功标记为 `result.json` 的 `frontendPublished=true` 及 `apply-final.log` 的 `APPROVAL_FRONTENDS_PUBLISHED`。此前失败尝试的日志和 `rolled-back.json` 仅记录历史自动回退，不代表最终状态。

## 运维注意及回退

发布时发现网关与 Portal 注册表的单文件挂载仍引用旧文件 inode；仅修改宿主文件并执行 Nginx reload 不足以刷新。已重启原网关与原 Portal 后端以刷新挂载，镜像和容器 ID 均保持；审批业务后端未重启。后续写入绑定配置保留 inode，并核对容器内实际内容。

应用清单仅从原清单修改名称与可见性，不将生成器补全的内部默认值直接回写为源清单；原路由声明保留，通过清单校验后刷新预览服务。

如需回退，先取得平台变更锁并核对没有后续发布：以 `previous/` 原配置恢复对应文件（保留文件 inode），使用 `rollback.private.json` 恢复原 Portal 前端，校验并重载网关、同步 Portal 注册表，停止本次新增审批前端，然后刷新统一预览。备份数据库仅供灾难恢复；本次发布未改变审批数据库结构，普通前端回退不恢复数据库，避免覆盖发布后新增业务数据。
