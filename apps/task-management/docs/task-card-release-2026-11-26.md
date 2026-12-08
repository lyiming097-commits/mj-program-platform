# 任务卡片修复正式发布

用户明确要求“部署”后，于北京时间2026-11-26 18:14切换前端，18:19完成上线验收和清理。版本为 `mj_program/task-management-frontend:task-card-20261126-v1`，镜像ID为 `sha256:a8b35ef8abf9fd16de08e5a7167f966811962811f0d4edd8d3ea5043997957f7`。

## 生效范围

- 任务正文与悬停操作共用单个完整外框，解决接缝和光圈遮挡；桌面两排按钮间距统一4px，仍只悬停展开，不挤动相邻节点。
- 编辑开始／要求完成日期时保留已展开外框和各节点按钮，原生日历失焦后恢复悬停规则。
- 卡片按钮缩小和柔化、下方次级操作统一蓝色、元信息即时提示。
- 未分配“分配”常驻正文并打开内联负责人选择；确认阶段分为完成待确认／终止待确认，权限和版本校验保持。
- 打开的浮层随锚点位置变化；列表和每日提醒看板按9个显示阶段计算宽度与脑图边界，避免末列裁切。

仅重建 `mj_task_management_frontend`。API、跨日worker、数据库及其余111个非目标容器在切换时ID与启动时间保持。无数据库迁移、初始化或生产业务写入。

采用上一正式版本 `task-workflow-20261126-v1` 的冻结源码，仅合入已审查的23个前端运行文件、7个源码测试文件及相关测试目录；共享组件和工作台布局沿用正式基线，未发布无关工作。按平台规范使用 `scripts/frontend-release.py check/build --app task-management --env-file server.env.docker --source-root <冻结目录>`；保留旧哈希静态资源供已打开页面加载。

## 验证

- 冻结来源前端单元测试627/627、浮层边界4/4通过；开发阶段相关浏览器回归20项通过。
- loopback候选及公网正式编译页面均通过9项卡片检查和1项完整公司／部门列表流程。包含原生日历点击／取消／保存、按钮保留、分配409、管理员分配、权限撤回、模态操作、9阶段布局、筛选记忆和内部滚动。
- 正式首次卡片检查7通过、2失败（一个子场景及其父测试）：分配框可见后立即按Esc，未等待组件自动聚焦，关闭等待超时。原样复跑9/9通过；随后测试增加“等待自动获得焦点”的断言，再次9/9通过。没有强制聚焦、跳过断言或修改产品源码来绕过验收。首次失败日志和截图保留，工作区测试同步了等待条件；冻结源码与已构建镜像未改变。
- 候选／正式55个静态资源与入口哈希一致，旧入口仍可访问且哈希保持；匿名受保护API仍返回401。
- API就绪返回 `{"ok":true,"database":"ok"}`；前端、API、worker、数据库均healthy且重启次数0。正式镜像与候选一致，源码manifest未变。
- 所有浏览器业务API均模拟或拦截，未用真实账号写测试任务。任务池独立Vite夹具仅计入开发检查，未冒充正式编译页面验收；真实设备操作不在本次自动化覆盖范围。
- `:server` 标签已指向新前端镜像，临时候选容器已停止并移除，正式版本和备份保留。

## 备份与证据

发布目录：`backups/apps/task-management/task-card-release-20261126-LnsxzO/`。

写入前确认备份路径位于 `/dev/sda` XFS，UUID为 `b6a8a116-d267-4755-b300-758729d7750b`。目录包含只读数据库dump、旧前端静态文件和镜像、冻结源码及SHA256清单。

关键证据在 `evidence/`：`source-manifest.json`、`approved-source-changes.json`、`production-build.log`、`frozen-unit.tap`、`frozen-boundaries.tap`、`candidate-verified.json`、`production-verified.json`、`production-card-browser.first-failure.json`、`production-card-browser.json`、`production-board.tap`、`production-assets.json`、`cutover.json`、`public-api-health.json`、`release-complete.json`。每次卡片检查的独立日志和图片在 `card-browser/` 中。

## 回退边界

回退仅恢复上一前端镜像 `mj_program/task-management-frontend:task-workflow-20261126-v1`，使用本目录的 `compose.base.yaml`、`compose.apps.yaml`、`previous.override.yaml`，明确 `--env-file server.env.docker`，仅对 `task-management-frontend` 执行 `up -d --no-deps --no-build --wait`，并持平台变更锁。不要恢复数据库dump或重建其他服务；本次没有数据库变更，恢复dump会覆盖发布后的正常业务。回退后重新核验入口、镜像、健康及对应资源。

后续改动仍先统一预览，用户明确要求后再正式发布。
