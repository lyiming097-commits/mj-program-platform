# 审批记录布局优化与正式发布（2026-11-11）

状态：用户查看宽屏修正后的截图并明确要求“发布吧”，本轮审批记录布局已于 2026-11-11 13:32（北京时间）完成正式发布。

正式入口：https://oa.hzmaijie.com:4433/__preview/exit ，退出预览并保留平台登录。进入审批中心的“待我处理／我创建的／我已处理／抄送我的”查看。统一预览仍可通过 https://oa.hzmaijie.com:4433/__preview/start?app=portal 使用。

## 调整范围

- 表头逐列筛选集中为工具栏：申请标题、发起人、状态；“更多筛选”保留流程／分类／处理人、节点、发起日期、任务到达日期，收起时显示已启用的附加条件数量。清空按钮同时清除隐藏条件。
- 桌面改为七列：申请标题、审批流程、发起人、当前节点、时间、状态、操作。分类放在流程名下方，处理人放在当前节点下方；标题可查看详情，每行单独提供“去处理”或“查看”。
- 待处理默认按任务到达时间倒序，其他个人范围默认按发起时间倒序。“更多筛选”可切换时间列和排序方向，两类日期筛选继续独立生效。缺失的时间显示横线，不补造时间。
- 表头和分页固定，记录区域滚动；1440／1024 像素下七列完整显示，更窄桌面支持触控板、鼠标拖动和左右方向键横向浏览。
- 767 像素及以下使用卡片，显示标题、流程、状态、发起人、当前节点、处理人和时间；标题打开原详情，操作按钮进入原处理或查看入口。手机原人员搜索行为保留。
- 移除个人记录标题下的重复说明文字。首页及个人范围导航、详情抽屉宽度、流程管理、业务接口与权限均未调整。

业务源码仅修改 `frontend/src/ApprovalStatus.vue` 和 `frontend/src/approval-status.css`。复用 `PersonnelPicker`，没有修改共享组件或其他应用。

## 预览阶段验证

产物目录：`.codex-artifacts/approval-record-layout-20261111/`。

- `npm --prefix apps/form-designer/frontend run build`：通过 TypeScript 与 Vite 构建。保留既有单包大于 500 kB 的提示。
- `node --test --test-name-pattern='审批记录优化|记录人员筛选' apps/form-designer/frontend/tests/platform-integration.browser.test.mjs`：10 项针对性检查通过，33 项不相关用例按名称跳过。
- 检查范围包含四类记录归属、部门及历史姓名筛选、全部条件组合与清空、分页复位、时间排序、查看详情、进入处理、失败重试、长标题换行，以及 768 像素下的键盘／鼠标横向浏览与拖动不误开记录。
- 已人工核对 1440／1024 像素桌面与 390／360 像素手机截图，页面没有整体横向溢出。截图分别为 `approval-records-desktop-*.png`、`approval-records-mobile-*.png`。
- 浏览器使用真实 Vue 页面及隔离的模拟 API，没有创建生产测试审批。手机验证是浏览器视口测试，未作为钉钉真机验收。
- 统一预览健康接口正常，正在运行的审批 Vite 已提供本次工具栏和卡片源码。曾尝试直接使用本地预览端口运行浏览器用例；该端口的 HMR 指向公网认证通道，出现 `WebSocket closed without opened.`，记录于 `preview-browser.log`，不作为验收通过结果。最终有效浏览器结果为独立测试 Vite 的 `browser.log`。

`before/` 保存本轮修改前两份业务源码及原测试文件，供本轮差异审阅。以上为预览阶段记录；正式发布结果见下文。

## 宽屏列宽修正

用户随后反馈宽屏截图中标题列占用过多空白。原规则给其他列设置百分比或固定宽度，标题列取得全部剩余空间，因此只验收 1440／1024 像素不足以发现宽屏问题。

已将 1600 像素及以上桌面的七列统一按 26／20／10／18／14／6／6 的比例分配，标题列不再独占剩余宽度。较窄桌面及手机布局沿用本轮预览的既有规则。宽屏修正已随本轮一并发布。

补充 2048／2560 像素检查，并截图核对仅一条短标题记录的情况。当前 `审批记录优化` 范围的 11 项浏览器检查与 TypeScript／Vite 构建通过，34 项无关用例按名称跳过。证据目录：`.codex-artifacts/approval-record-wide-layout-20261111/`，包括 `browser.log`、`build.log`、`approval-records-single-2048.png` 和 `approval-records-single-2560.png`。

## 正式发布

发布目录：`.runtime/approval-record-layout-20261111-052919/`。以 `approval-mobile-components-20261111-045003/source` 的上一正式源码为基础，只叠加两个业务文件及对应浏览器测试文件；修改前快照与正式基线一致。冻结构建与用户验收的预览构建逐文件哈希一致，没有囊括工作树的其他改动。

只更新 `mj_form_designer_frontend`。新镜像为 `sha256:25eecfeb7d832731de8d6e47cfef32d7973963e7ce82ac36fafec71e2a77e990`，旧镜像为 `sha256:e8dc6df1b416b769400a7b9f6ad8f6bef22f1834ca34fab2998b6d165e538d51`。审批后端、Portal、Auth 和其他应用容器均未变更；没有数据库迁移。新镜像保留旧哈希资源，兼容已打开的页面。

审批数据库备份为私有目录 `previous/approval-before.dump`，26,237 字节，已用 `pg_restore --list` 校验。回退配置、运行配置快照和数据库摘要记录于发布目录。切换持有平台变更锁，使用仅包含审批前端的 Compose 配置及 `--no-build --no-deps`，失败自动恢复旧前端。

冻结构建通过 TypeScript 与 Vite 检查。正式构建、正式网址静态资源分别通过 12 项针对性浏览器检查，覆盖本轮 11 项布局检查及既有人员筛选回归，每轮跳过 33 项无关用例。API 响应在隔离浏览器中模拟，未创建生产测试审批。线上入口及 JS/CSS 哈希与发布包一致，审批前端、审批后端、Portal 和网关健康；匿名受保护 API 仍返回 401。

证据包括 `source-manifest.json`、`approved-source-changes.json`、`preview-build-equivalence.json`、`prepared.json`、`built-records-browser.log`、`public-records-browser.log`、`containers-before.json`、`containers-after.json`、`result.json`、`completion.json` 和 `final-health.json`。

必要时执行 `python3 .runtime/approval-record-layout-20261111-052919/release.py --rollback` 恢复旧前端并检查健康；脚本拒绝覆盖后续其他前端版本，前端回退不恢复数据库。
