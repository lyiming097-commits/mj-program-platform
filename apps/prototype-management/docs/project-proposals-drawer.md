# 项目列表提议数量与抽屉

内部桌面校方／内部项目列表在版本数后新增“提议”，点击数量打开独立列表抽屉，0 条同样可查看。普通手机页面及项目回收站保持现状；独立工程同步覆盖管理和校方桌面。

- 源项目响应新增只读 `proposal_count`，统计全部阶段未删除提议，独立于抽屉筛选；关联子查询避免多部门、多人授权重复计数。BFF 原样转发，不新增端点或迁移。
- 现有项目范围校验继续约束学校、部门、个人授权及待完善项目；列表复用 `proposals/?project=<UUID>`，详情仍由 `allowed_actions` 控制操作。
- URL 使用 `project_proposals=<UUID>`，沿用 `pq/ps/pp/pscope`，嵌套详情使用 `proposal`。保留外层筛选、分页、滚动位置及按身份／项目类型隔离的导航记忆。
- 抽屉复用项目提议表格、阶段筛选、刷新和 20 条分页；内部项目保留全部／我提交／我负责范围。关闭上层详情返回列表，处理和删除后刷新数量，末页失效回退。
- 沿用共享详情抽屉、未保存及提交保护、Esc、Tab 和焦点归还。失败可重试，项目权限失效时移除旧列表；所属项目不一致的提议不会在本抽屉展示。

开发入口：`http://172.16.100.21:5197/prototype-management/`。测试使用隔离源 PostgreSQL 及浏览器模拟业务请求；证据放 `/tmp/project-proposals*`。本轮不更新生产容器，后续发布源服务及两个前端即可，内部 BFF 无新增运行配置。

## 验收结果（2026-11-23）

- 源服务隔离 PostgreSQL：404 项通过，包含新增 11 项统计、学校／部门／个人范围、待完善与删除项目及单查询检查；项目和提议原有回归一并通过。日志：`/tmp/project-proposals-backend-tests.log`。
- 内部 BFF：35 项通过，覆盖数量与项目筛选透传、有效身份及原授权集成。日志：`/tmp/project-proposals-bff-tests.log`。
- 两端类型检查和生产模式构建通过；源服务与 BFF 的 Django check、迁移一致性通过，无新增迁移；源 OpenAPI 生成及校验通过，实时开发 schema 包含 `proposal_count`。
- 浏览器：主流程 24 组、补充 8 组、嵌套深链接加载失败 1 组，共 33 组通过。覆盖 1440×960／1024×768、校方与内部项目、普通校方／查看／编辑／管理员／自动查看、搜索分页和历史、处理删除与末页回退、未保存和提交保护、权限失效、迟到响应、项目匹配、焦点及滚动、少量数据和错误高度、390×844 手机无新增列与入口。
- 主报告：`/tmp/project-proposals-browser-final.log`、`/tmp/project-proposals-browser/report.json`；补充：`/tmp/project-proposals-extra-browser-final.log`、`/tmp/project-proposals-deep-error-browser.log`。截图：`/tmp/project-proposals-browser/`。
- 热开发页面均返回 HTTP 200，源开发 API 在线 schema 已生效。浏览器业务接口在隔离上下文模拟，后端业务写入仅发生于隔离测试数据库与临时附件目录。未修改生产数据或更新生产容器。
- 构建仍有现有预览解析依赖的大 chunk 提示，不影响本次构建结果。临时 OpenAPI：`/tmp/project-proposals-openapi.yaml`。
