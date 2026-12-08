# 主干管理界面优化：预览与验证

状态：源码及统一前端预览，未正式部署；无数据库迁移，未重新生成离线 HTML。本记录仅说明本次增量，既有已上线功能见此前发布记录。

## 使用入口

[统一前端预览](https://oa.hzmaijie.com:4433/__preview/start?app=dev-management)，进入“权限分配 → 版本主干读写权限 → 管理主干”。预览沿用平台登录、原业务权限、生产 API 和操作审计。

右侧两页签、状态、工具栏和内容放在同一白色卡片；保留读写权限原有布局。名称关键词与类型、资料区、状态多选位于表头；默认仅启用，重置恢复默认。类型、资料区、状态多选勾选后立即生效，菜单不再显示完成／取消；Esc 仅关闭菜单，保留已生效选择。筛选在当前页面会话保留，身份变化重置。1024px 的宽表在卡片内部横向浏览，支持触控板和聚焦滚动区后的左右键，页面本身不横向溢出；更窄窗口沿用最小 1024px 桌面画布。

拖动手柄或使用上下键调整同资料区顺序；筛选后插入可见目标前／后，完整请求仍含同区隐藏、停用项，其余项相对顺序保留。拖动显示插入线，支持边缘自动滚动和 Esc 取消；保存中锁定重复操作及离开。失败恢复原顺序，409 刷新后提示核对，不自动覆盖。资料区归属继续通过编辑修改。

移除独立项纳管的 UI、专用状态、请求、后端视图、服务和 `/{id}/bindings` GET／POST 路由；清理废弃的纳管测试与夹具。既有受管关联、内容、授权和历史审计继续有效，独立项保持原管理方式；不增加全局永久删除。接口删除随后端正式发布生效，当前生产后端保持原版本。当前 API 说明见[默认项接口](../material-definitions-api.md)。

## 验证

完整写入测试使用全新 PostgreSQL 17.4 容器及独立数据库，临时存储在容器 tmpfs，不挂载生产库、附件、配置或 Secret。上游组织、产品快照由测试夹具提供，业务接口、权限、事务、附件、审计使用真实实现。

| 检查 | 结果 |
| --- | --- |
| PostgreSQL 后端 | 63 项通过：默认项、原主干授权、资料夹；含完整同区排序、停用项、403、409、审计、原绑定内容与历史审计保留、旧 bindings 路由不再解析。 |
| 新 UI 浏览器 + PostgreSQL | 11 项通过（含父测试）。验证卡片、表头组合筛选与重置、真实鼠标拖动、完整隐藏项顺序、跨区与原地禁止、长列表边缘滚动、Esc、键盘与焦点、保存锁、失败回退、409 刷新、草稿保留、身份迟到响应及附件读写。最终结果见 `browser-postgres.log`。 |
| 原有浏览器回归 | 15 项通过（含父测试）：生产／开发资料区、原主干权限、配置及管理身份、撤权与旧响应、离开保护。 |
| 相关前端单元检查 | 12 项通过。 |
| 统一预览源站完整 App | 4 个上下文通过：1440×960 管理员、1024×768 管理员／仅查看配置人员、390×844 窄窗口。实际 App 模块与测试会话、上游快照、隔离业务 API 验证；未知 API、模块失败和生产写入均为 0。 |
| 构建／Django／迁移／差异 | 前端构建、Django check、迁移漂移检查及差异检查通过，无新增迁移。构建产物仅存验证目录。 |

直接访问回环预览源站的每个上下文有 1 条既有 HMR WebSocket 提示，单独记入 `preview-verification.json`，无业务页面异常。预期 503、409、404 用于测试网络失败、并发和旧环境，不算未处理异常。正式预览登录链路保持原配置；未使用测试身份头访问生产。

### 增量：筛选即选即生效

类型、资料区、状态三个多选复用共享筛选组件现有 `commit-on-select` 能力，未修改共享组件或后端。点击选项后立即更新列表，可连续多选；Esc 或外部点击仅关闭菜单，不回退选择。

本次增量浏览器回归使用独立 SQLite API，11 项通过（含父测试），覆盖立即筛选、Esc 保留选择、组合筛选、重置、排序与只读身份。上表 PostgreSQL 结果为此前完整界面改造的验证，本次未重新执行 PostgreSQL。首次浏览器运行因模块加载时 `net::ERR_NETWORK_CHANGED` 超时，保留失败日志后重跑通过，未放宽断言。

前端构建、差异检查通过；统一预览源站的 4 个上下文再次通过，未知接口、模块失败及生产写入均为 0。增量日志为 `browser-immediate-select.log`、`build-immediate-select.log`、`preview-immediate-select.log`；对应预览截图和 `preview-verification.json` 已更新。预览可用，未正式部署，无新增技术债务或临时业务方案。

## 证据与复现

[证据目录](../evidence/material-management-ui-20261126/) 保存宽／窄屏、只读、表头菜单与滚动截图、预览结果及检查日志。

```bash
# DB_* 只指向全新的隔离 PostgreSQL。
.local/venvs/dev-management-materials/bin/python apps/dev-management/backend/manage.py test \
  dev_management_api.tests.test_material_definitions \
  dev_management_api.tests.test_version_main_permissions \
  dev_management_api.tests.test_material_collections --noinput
node --test apps/dev-management/frontend/tests/material-definitions.browser.test.mjs
node --test --test-concurrency=1 \
  apps/dev-management/frontend/tests/version-main-permissions.browser.test.mjs \
  apps/dev-management/frontend/tests/material-areas.browser.test.mjs
node --test apps/dev-management/frontend/src/components/three-level-permissions.test.js \
  apps/dev-management/frontend/src/data/permission-notice.test.js
npm --prefix apps/dev-management/frontend run build -- --outDir /绝对路径/验证产物
```

## 交付边界

本次计划功能完成，无新增技术债务或临时业务方案。正式发布按平台流程另行执行，届时需配套发布后端接口删除；本次未进行生产写入验收或压力测试。既有 P2 测试稳定性事项保持原记录，不因本次增量重新列为新增债务。

后续状态：北京时间 2026-11-26 16:20:15，本记录相关更改已全部正式发布，删除配套迁移0087已应用；原预览记录保留。详见[正式发布](all-unpublished-release-20261126-080723.md)。
