# 拖入下级自动展开（2026-11-04）

## 行为与范围

- 将标签或任务拖入另一节点的下级，在服务端确认移动成功后，自动展开目标节点一层，让移入内容可见。
- 空节点第一次获得下级、单选和多选使用同一行为；被移入分支内部原有折叠、其他分支的展开状态不变。
- 仅悬停、取消拖动、非法落点、服务端失败及个人工作中的同级前后排序不触发展开。
- 沿用现有用户／视图／入口的展开记忆，刷新后恢复。日期、全部主树、我的任务及交办入口共用个人工作移动处理。
- 不改变移动权限、父子关系校验、主动／携带筛选、任务日期或样式。不修改数据库，不整理 11 月 4 日存量业务数据；该事项尚未明确对象。

## 原因与实现

普通树移动已有目标展开逻辑，个人工作 `moveTimelineNodes` 缺失了相应步骤。其原有代码只处理旧交办入口迁入后的父路径，没有展开一般目标。

在 `TaskWorkspace.vue` 的 `applyTimelineResponse` 之后，从折叠集合移除 `inside` 落点。必须在应用服务端树和恢复展开记忆之后执行，否则新获得下级的节点可能被默认收起规则覆盖。继续使用原同步记忆监听，无新缓存、定时器或接口请求。

## 验证与交付

- 新增 `frontend/tests/drop-expand.browser.test.mjs`，旧代码下“全部”测试复现目标任务没有展开；修复后“全部／我的任务／日期”三项浏览器测试通过。
- 每项覆盖：失败不展开、拖入已收起任务、混合多选拖入标签、空标签首次获得下级、不展开搬入分支内部、不改变无关分支、同级前后排序和刷新记忆。所有业务接口 mock，未操作真实任务。
- 前端单元测试 349 项通过；构建通过，仅既有大包提示。
- 既有部门位置／任务混合拖动、权限与版本冲突两项浏览器回归也通过，见 `department.log`、`transfer.log`；合计 5 项浏览器测试通过。
- 证据目录 `/tmp/task-drop-expand-IIFRi0`；修改前文件 `TaskWorkspace.before.vue`，复现 `before.log`，修复后 `after.log`，单元测试 `unit.log`，构建 `build.log`。
- 截图 `/tmp/task-drop-expand-browser-w7tYxY/drop-expanded.png` 已目视检查，沿用原节点和控件样式。
- 本轮按平台、前端复用及可测试交互规范做最小行为补丁，不重做组件或修改外观。开发完成先提供[统一前端预览](https://oa.hzmaijie.com:4433/__preview/start?app=task-management)，保留正式登录与权限；随后用户明确要求部署，正式结果见下节。
- 预览连接正式 API，预览里的实际拖动会保存真实位置；以上自动化验收使用隔离 mock，不向正式业务 API 写入。

## 正式发布（2026-11-04，Asia/Shanghai）

- 已于 09:45:14 完成正式发布及原入口验证。入口保持 `/task-management/workspace/`，不要求使用新链接。
- 发布目录：`/usr/local/mj_program_platform/backups/apps/task-management/drop-expand-20261104-ZmzxRx`。以上一版正式 `unassigned-dates-20261104-v1` 的冻结源码为基线，仅覆盖 `TaskWorkspace.vue` 本次 3 行（含注释）修改及测试、文档；未把脏工作区其他修改打入发布包。
- 新前端镜像 `mj_program/task-management-frontend:drop-expand-20261104-v1`，ID `sha256:823e5a06b9c448e6b196fabe8189e3c50bd311bd69811954a4f76f50a503a3e0`。资源 `index-A-7ov7dy.js`、`index-6yLoxI2u.css`；CSS 只因 Vue 组件作用域及其动画名称哈希变化而变化，规则未变。
- Node 22 构建阶段镜像执行全部 349 项单元测试通过。发布静态包的 3 项拖动浏览器测试通过，原正式地址再执行相同 3 项全部通过；业务 API 全部 mock，不写真实任务。初次从冻结目录执行测试缺少 Playwright，改为从有现成依赖的工作区执行逐字节一致的测试文件，测试页面仍加载发布包。
- HTML、JS、CSS 与发布产物逐字节一致，HTML no-cache、哈希资源 immutable；健康接口 200，未登录工作区 401。仅任务前端重建，任务后端、工作服务、数据库及所有非目标平台容器身份和启动时间均保持不变，见 `public-verification.log` 和 `task-containers-after.txt`。
- 发布前数据库备份 `task-management.dump` 并通过 `pg_restore --list` 验证，SHA-256 `1268bd22d7068677f0ac569cdb5c8cf9dde481f6e979c67276d68869379695b8`；源码与构建输入归档 `source-and-build-inputs.tar.gz`，SHA-256 `b01449d45aeab541622bf2020ed3c644b25cebbd2881265a141b0f8cc82fddf2`。本轮无 schema／后端变更，不运行迁移、数据库恢复或业务初始化。
- 旧 Compose 不支持等待参数，首次尝试在重建前退出；改用现有启动及健康轮询方式。随后一次保护检查把其他临时构建容器误计为非目标服务变化，已自动回滚前端；改为按正式平台 Compose 项目核对所有服务后重新发布，完整验证通过。两次诊断记录均保留在发布目录，未通过放宽正式服务核对跳过验证。
- 回滚镜像 `mj_program/task-management-frontend:before-drop-expand-20261104-ZmzxRx` 及 `rollback.override.yaml` 保留；回退只换前端镜像，不恢复数据库。临时静态测试容器验证后移除，正式服务、备份和镜像保留。
