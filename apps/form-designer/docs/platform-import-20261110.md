# 独立新版审批中心接入记录

日期：2026-11-10。用户确认“采用这版吧”后，新版审批与门户前端已正式发布。当前入口、镜像、备份及验证见 [正式发布记录](frontend-release-20261110.md)。下文保留此前源码导入、首页接入及统一预览的阶段记录，其中“未正式发布”描述的是当时状态。

2026-11-10 节点设置布局优化：审批／执行／抄送三个桌面设置面板统一标题、字号、36px 控件和字段间距，标签按内容宽度靠左排列，隐藏与标题重复的节点类型及设置标题。面板宽度达到 600px 后，节点名称与人员来源并排；缩窄恢复单列，沿用原侧栏拖动能力。已选人员使用带数量的紧凑列表，空列表不再渲染空的有序列表及多段留白；说明与删除区分开，删除按钮收为右侧普通大小。改动仅作用于桌面节点设置，手机继续使用原布局和人员控件，未改变人员规则、字段权限、保存或删除行为。前端类型检查／构建及审批集成全部 15 项浏览器检查通过，含 1440／1024px 人员选择、排序保存、拉宽面板截图、390px 回归与未保存保护。人工核对 `frontend/artifacts/platform-integration/node-settings-copy-wide-1440.png`、`node-settings-executor-1440.png`。仍仅前端预览，未正式发布。

2026-11-10 人员选择入口合并：按用户反馈将独立部门下拉、人员搜索及常驻候选列表合并为一个“搜索人员”框，审批／执行／抄送节点共用。展开默认浏览部门，选择部门进入其成员列表；同一输入框支持搜索人员或部门，点击“全部部门”回到全局搜索。支持连续勾选、完成／外部点击／Esc 收起、焦点归还及键盘选择；已选成员和处理顺序仍位于下方。复用 Auth 目录快照与共享目录匹配工具，部门浏览与成员多选的组合交互封装在本 App 既有 `WorkflowAssigneePicker.vue`，未修改共享单选器或后端。菜单挂载到 body，跟随触发器定位并适配可视区域，节点切换或进入手机宽度时清理；手机沿用原控件。

本次构建及类型检查通过。审批集成 15 项浏览器用例中首轮 12 项通过；人员用例补正为先收起菜单再点击后方排序按钮后，1440／1024px 两项通过；390px 首轮加载空白超时，单独复查通过。覆盖部门拼音搜索、部门内人员范围、直接拼音／ID 搜索、同名区分、多选与排序保存、空结果保留已选、键盘及收起焦点、节点切换和手机宽度菜单清理。已人工检查截图 `frontend/artifacts/platform-integration/assignee-departments-1440.png`、`assignee-search-1440.png`、`assignee-picker-1024.png`；截图使用隔离测试目录数据。统一预览健康检查正常，本次仅更新前端预览，未再次更新后端或正式发布前端。

流程表单标签补充：新建／编辑时在门户顶部新增“流程表单”，与“审批中心”共用同一应用实例。切换保留草稿，关闭通过子应用未保存确认，保存／发布时禁用切换和关闭；仅接受审批 iframe 的同源状态消息。修正从工作台关闭后台编辑页时未等待恢复编辑而跳过确认的问题，并移除嵌入编辑页的旧顶部留白。本次通过 46 项浏览器检查（审批集成 11、门户审批 8、门户导航 27），最终样式调整后重跑两个新建流程用例及两个前端构建。截图 `.codex-artifacts/portal-approval-home/approval-editor-tab-1440.png`、`approval-editor-tab-1024.png`；日志 `.runtime/approval-editor-tab-browser-20261110.log`、`.runtime/approval-editor-tab-navigation-20261110.log`、`.runtime/approval-editor-tab-final-browser-20261110.log`。测试使用隔离 API，未创建生产流程，仍仅在统一预览验收。

本次预览补充：按用户要求将桌面审批入口统一到“内部管理 → 审批中心”，旧门户审批链接和已保存页签合并到新版入口，其他应用分类不重复展示。门户标记的同源 iframe 内移除应用自己的平台顶部栏和页面标签，默认直达审批工作台；编辑页保留返回入口和未保存保护，独立打开及手机端保留原外壳。

此补充通过 43 项浏览器检查（门户审批首页 6、审批应用集成 10、门户导航 27）及两个前端构建，包含真实双前端嵌入、1440/1024 尺寸、入口归类、旧链接恢复、编辑返回确认和手机行为。浏览器使用隔离 API，未写入生产审批数据。最终截图：`.codex-artifacts/portal-approval-home/approval-workspace-1440.png`、`approval-workspace-1024.png`；日志：`.runtime/approval-portal-entry-tests-final-20261110.log`、`.runtime/approval-portal-entry-tests-20261110.log`、`.runtime/approval-portal-navigation-tests-20261110.log`。统一预览健康检查正常，尚未正式发布前端。

## 来源与范围

- 用户来源仓库：https://github.com/lyiming097-commits/mj-program-platform
- 来源提交：`c0870f4b501adc16ac051d44cb65acf845fa95db`。
- 新业务目录为 `apps/form-designer`，不是来源仓库的 `apps/approval-center`。
- 先用平台脚手架生成 `form-designer`，再移入此目录的业务源码。保留独立服务、路由、数据卷和 Secret 定义，网段按当前平台分配。
- 应用名称：审批中心（新版）；门户入口 `visible: false`。页面 `/form-designer/`，API `/api/form-designer/`。
- 按后续用户要求同时修改原 Portal 桌面首页，保留其他工作树修改；未导入原电脑的数据库、账号、演示数据或凭据。

## 兼容修正

1. 同源 API 基址改为完整 origin，使真实共享会话库能构造 URL；业务权限保留在应用后端，身份使用平台共享会话。
2. 顶栏对齐真实组件契约，接入返回门户、组织目录、退出登录和退出代理。退出代理失败保留会话并显示错误。
3. 顶栏离开动作接入设计器 dirty/busy 保护，共享“是否放弃修改”弹窗；取消和失败继续保留草稿。
4. 配置真实 platform-ui、Vue 和图标模块，生成共享组件所需 Tailwind 工具样式；宿主和 Docker 都能构建。
5. Vite 使用统一预览 HMR 配置，Docker 按现有模板复制所需预览模块。显式 standalone 开关替代开发模式自动绕开平台链接的行为。
6. 三处画布空白点击复用共享完整点击指令，跨界拖动不误关节点设置或取消选择。
7. 独立清单包含正式域名、CSRF 来源和 25 MB 请求上限，以支持原业务 20 MB 附件限制。

## 验证与证据

| 检查 | 结果 |
| --- | --- |
| `appctl.py check --skip-secrets` | 22 个应用清单和生成模型通过；生产 Secret 未检查 |
| Django check | 通过 |
| 后端真实 PostgreSQL 测试 | 66 项通过，包含授权、代理目标、来源校验和版本冲突 |
| `makemigrations --check --dry-run` | No changes detected |
| 前端 typecheck / build | 通过 |
| 后端 Docker 构建 | 通过 |
| 前端 Docker 构建 | 通过；本次使用 `NPM_REGISTRY=https://registry.npmjs.org`，默认镜像源安装长时间无进展后终止 |
| 新应用浏览器验收 | 9 项通过：1440/1024/390 尺寸、申请草稿、无权限、代理退出失败、未保存保护、门户深链、审批导航及提交中保护、画布跨界拖动 |
| Portal 首页接入浏览器回归 | 4 项通过，覆盖 1440/1024 布局、四类记录、发起入口、无权限/空状态及手机隔离 |
| 原 Portal 应用导航回归 | 27 项通过；页签数量断言改为只统计“打开的应用”导航，避免把审批业务页签计入 |
| 全平台遮罩静态检查 | 通过 |
| 共享遮罩浏览器回归 | 8 个子用例通过 |
| CRM / 商城代表遮罩回归 | 通过 |
| `scripts/test-app-backdrop-dismiss.browser.mjs` | 13 个子用例中 10 项通过；help、reward、task-management 等待弹窗可见超时，尚未归因，不声称全量通过 |

浏览器测试使用真实平台组件与测试上下文内的 API 拦截；这不代表生产 Cookie 登录及真实组织目录已验收。初次加载保留 45 秒等待，并将浏览器测试的 Vite 缓存与统一预览隔离，避免依赖优化互相影响。提交期间共享抽屉使用 inert/aria-hidden，测试显式读取可见的忙碌状态。完整日志在 `.runtime/approval-home-final-browser.log` 和 `.runtime/approval-task-guard.log`。

截图：

- [桌面首页](../frontend/artifacts/platform-integration/home-1440.png)
- [桌面申请抽屉](../frontend/artifacts/platform-integration/application-1440.png)
- [手机首页](../frontend/artifacts/platform-integration/home-390.png)
- [手机申请抽屉](../frontend/artifacts/platform-integration/application-390.png)

隔离构建镜像：

- 后端 `mj-test/form-designer:integration-20261110`，SHA-256 `a73273593c64c57b0c7b06fc410ef2dc0a71f618fef12e28b779dd0d6e410d31`。
- 前端 `mj-test/form-designer-frontend:integration-20261110`，SHA-256 `a4f278541423f6c3570fc51ec5c4747736b503ce7e6737e8b86ea0bea87998d5`。

## 已启用的真实预览

首页入口：https://oa.hzmaijie.com:4433/__preview/start?app=portal 。独立应用入口：https://oa.hzmaijie.com:4433/__preview/start?app=form-designer 。未登录正常跳转 Auth，预览资格和业务权限继续独立检查。

2026-11-10 05:07 UTC 使用平台变更锁完成初次 API 注册，操作记录在 `.runtime/form-designer-preview-20261110-050723/`：

1. 备份 Auth 数据库并使用 `pg_restore --list` 校验，保存既有运行配置、镜像和容器状态，仅生成本应用三个 Secret。
2. 通过正式运行配置生成器加入 `pendingApps: [form-designer]`，保留 `portal.visible: false`，网关接入新 API，排除正式前端路由。
3. 启动本应用独立 PostgreSQL 和后端，后端使用已通过 66 项测试的镜像 `mj_program/form-designer-backend:preview-20261110-050723`；未导入旧数据或测试数据。
4. Nginx 候选配置检查通过。Auth 和网关更新凭据挂载及网络时固定使用原运行镜像；保留 Auth 迁移开关。Portal 后端镜像和容器保持原运行状态。
5. 重启统一前端预览。`result.json` 为 `ok: true`、`frontendPublished: false`。预览发现 21 个有前端路由的应用，包含本应用（全平台清单数为 22）。
6. 新后端、数据库、原 Auth、网关、Portal 均 healthy；新 API readiness 返回 200，首页业务接口未登录返回 401；原 Portal readiness 和旧审批 readiness 正常。本应用真实组织目录读取成功，验证时 revision 为 5179（仅记录数量与版本，不输出人员信息）。

执行器异常时可回滚运行配置和接入服务并停止新增服务；实际执行成功，备份和新增数据库卷均保留。正常用户登录后业务页面、首次权限配置及真实流程仍需用户预览验收。

原平台首页集成：四类个人记录及新“发起审批”区域使用新 API；点击流程/记录在同一审批页签内进入，已有编辑先经过未保存保护。首页测试截图在 `.codex-artifacts/portal-approval-home/`，为隔离测试数据。最终针对本次改动的后端 66 项、浏览器 40 项（新审批 9、首页 4、原导航 27）均已通过；两套前端 build/typecheck 和 22 个清单检查通过。早期全平台遮罩回归的 3 项超时仍保留在上表，不视为已解决。

前端正式发布及是否替换现有审批中心仍待用户预览验收决定，依据根目录 AGENTS.md 的预览优先要求。

## 隔离验证复现

2026-11-10 桌面编辑布局预览调整：移除重复的“返回审批中心”入口，由顶部审批标签切换；编辑导航缩为 40px，预览／保存靠右，表单画布取消 904px 宽度上限及整屏最小高度，外边距缩为 12px，空表单保留组件拖入提示。窄屏布局和手机返回入口保持原行为。

本次 `npm --prefix apps/form-designer/frontend run build`（含类型检查）通过；`node --test apps/portal/frontend/tests/approval-home.browser.test.mjs apps/form-designer/frontend/tests/platform-integration.browser.test.mjs` 共 20 项通过。覆盖 2048／1440／1024px 编辑页、添加字段、标签切换保留草稿、关闭取消／放弃、保存失败及忙碌保护，并完成现有 390px 首页与申请抽屉回归。人工检查了宽屏空表单及 1024px 字段编辑截图：`.codex-artifacts/portal-approval-home/approval-editor-tab-2048.png`、`approval-editor-field-1024.png`。统一预览健康检查正常，前端未正式发布。

2026-11-10 新增桌面表单三栏拖动：两条分隔线分别调整组件栏和属性栏，画布自动伸缩，提供最小宽度、窗口缩小时重新适配、键盘微调与双击复位；当前应用实例保留宽度选择，手机布局保持原行为。使用独立的 `FormDesignerLayout.vue` 管理网格宽度及指针捕获，流程节点抽屉继续沿用原布局。构建及类型检查通过，上述两套浏览器回归共 22 项通过，包含 1440／1024px 鼠标双边拖动、键盘边界、窗口缩放、390px 上下布局、切换流程设计、字段和名称保留。截图：`frontend/artifacts/platform-integration/resizable-panels-1440.png`、`resizable-panels-1024.png`；真实门户宽屏截图仍位于 `.codex-artifacts/portal-approval-home/approval-editor-tab-2048.png`。统一预览健康检查正常，未正式部署。

2026-11-10 主管与指定人员规则调整：用户确认审批“直属主管”取发起人所属部门主管，已移除审批节点的分类主管解析，改用 Auth 同版本部门主管快照；保留多部门／多主管去重、排除本人、无有效主管时拒绝发起及已有任务快照。桌面指定成员支持部门筛选、姓名／ID／拼音搜索、连续多选与审批／执行顺序调整，手机布局保留。真实共享组件构建及类型检查通过，隔离 PostgreSQL 后端 69 项测试、门户与审批浏览器 24 项通过。截图：`frontend/artifacts/platform-integration/assignee-picker-1440.png`、`assignee-picker-1024.png`。后端候选镜像为 `sha256:8886b28898a31d00084813db4e2257476b8f54cb24eb89b4c4172d7a993b47ce`；更新与回滚准备记录在 `.runtime/form-designer-assignees-20261110/`，实际生效状态以该目录 `result.json` 为准。前端继续统一预览，未正式发布。

2026-11-10 06:57 UTC，用户明确授权“仅更新审批后端，前端继续预览”后完成更新。仅重建 `form-designer-backend`，运行镜像与上述已测试镜像一致，未执行数据库迁移；原数据库容器保持不变。更新前的数据库备份 `before.dump` 已通过 `pg_restore --list` 校验，原镜像与回滚配置保存在同一运行目录。`result.json` 确认为 `ok: true`、`frontendPublished: false`；后端 healthy、API readiness 为 200、未登录目录请求为 401，统一预览健康检查正常。更新后的后端只读核验 Auth 真实组织版本 5179：141 名员工、41 个部门，141 名员工均含全拼及首字母，94 名员工的所属部门配置了非本人的主管，部门结构字段完整且主管 ID 去重。没有创建真实申请或修改组织数据；用户正常登录后的业务操作仍由预览验收。隔离测试容器与网络已清理，前端未正式发布。

在仓库根目录运行，端口 15439 必须空闲：

```bash
docker compose -p mj-form-designer-check -f apps/form-designer/backend/test-postgres.compose.yaml up -d --wait postgres
docker compose -p mj-form-designer-check -f apps/form-designer/backend/test-postgres.compose.yaml build check
docker compose -p mj-form-designer-check -f apps/form-designer/backend/test-postgres.compose.yaml run --rm check
docker compose -p mj-form-designer-check -f apps/form-designer/backend/test-postgres.compose.yaml run --rm check python manage.py makemigrations --check --dry-run
docker compose -p mj-form-designer-check -f apps/form-designer/backend/test-postgres.compose.yaml build --build-arg NPM_REGISTRY=https://registry.npmjs.org frontend-check
npm --prefix apps/form-designer/frontend run build
node --test apps/form-designer/frontend/tests/platform-integration.browser.test.mjs
docker compose -p mj-form-designer-check -f apps/form-designer/backend/test-postgres.compose.yaml down
```

浏览器依赖读取仓库 `.codex-artifacts` 的 Playwright。测试容器停止后 tmpfs 数据自动丢弃，镜像保留；这些测试容器不属于生产平台项目。

## 2026-11-10 审批中心人员筛选统一（预览）

从节点选人中提取 `PersonnelPicker.vue`，通过 `personnel-directory.ts` 适配普通成员目录、受保护的权限目录及只有姓名的旧记录。所有桌面人员入口使用同一输入框：浏览部门、进入部门选成员，也可直接搜索姓名、稳定 ID、全拼或首字母。单选后收起，连续多选不收起；已有节点成员排序继续由 `WorkflowAssigneePicker.vue` 管理。菜单支持键盘操作、抽屉内焦点、点击外部关闭、清除后焦点归还和窗口边缘定位。

覆盖人员排查／替换、总管理员、分组管理员、页面咨询人员／访问成员、成员字段默认值／设计预览／审批填写／任务编辑／数据记录、成员条件分支、转交／加签和各记录页的专用人员筛选。人员排查保留历史离职成员，替换仍限定有效在职且不在当前节点的人员。总管理员的选择只修改当前权限的直接人员规则，保留部门授权、排除及其他业务权限；分组管理员继续保留原主管配置、50 人上限与 revision/orgRevision。手机端继续渲染原有选择控件。

数据管理的示例申请人候选及默认姓名已替换为真实目录；保存要求选择申请人，导入缺少申请人的数据需先补齐。旧记录申请人接口仅返回姓名，筛选据此精确匹配，同名分组提示“同名记录按姓名筛选”，不冒充按账号隔离。成员字段存储稳定 ID，筛选保留 ID 大小写差异。

验证结果：构建及 TypeScript 检查通过；完整 `platform-integration.browser.test.mjs` 共 23 项通过，随后补充 ID 大小写用例并定向复验数据管理 1 项通过。新测试覆盖历史人员、候选限制、未保存取消、权限规则和主管配置保留、抽屉内 Esc／焦点、多选、只读／隐藏字段、草稿恢复、转交禁止本人及忙碌状态、失败保留输入、姓名精确筛选与清空、成员默认值和分支保存 ID。原有 1440／1024／390px 外壳和申请抽屉、门户集成、拖动布局回归继续通过。API 全部由隔离浏览器拦截，没有提交真实申请或变更生产权限。

人工检查截图：`frontend/artifacts/platform-integration/personnel-replacement-open.png`、`personnel-replacement.png`、`personnel-permissions.png`、`personnel-group-1024.png`、`personnel-application.png`。历史原型的数据管理使用仅供 Vite 测试的 `tests/fixtures/personnel-controls/` 挂载实际组件，不增加业务入口。

仅前端统一预览更新，未更新审批后端或正式前端部署。构建保留既有体积提醒（主 JS 约 517 kB，gzip 约 162 kB）；不将构建视为正式发布。

## 2026-11-10 发起审批抽屉尺寸修正（预览）

浏览器复现了 1440px 视口中 720px 抽屉内的表单仅有 650px 宽、操作栏悬在正文后且底部空出大块区域的问题。原因是填写内容沿用了旧弹窗的宽高限制；应用内的拖动手柄还通过 dialog 角色选中了整屏遮罩。现仅在审批 App 内修正：手柄定位到共享内容面板；桌面填写页占满面板，标题和操作栏固定，正文独立滚动，窄抽屉按实际宽度改为单列。未修改共享抽屉组件、手机样式和工作台内联表单布局。

构建及类型检查通过，`platform-integration.browser.test.mjs` 共 24 项通过。新增尺寸断言可在修正前重现失败，验证 1440／1024px 下完整铺满、半屏初始宽度、鼠标与键盘调整、整屏遮罩和窗口限宽；门户 iframe 中长表单验证窄宽换列、正文滚动及固定头尾，既有 390px、草稿、人员选择、忙碌和未保存保护回归通过。API 均为隔离替身，未修改生产数据。截图位于 `frontend/artifacts/platform-integration/application-1440.png`、`application-1024.png`、`application-embedded-long-1024.png`。统一预览健康检查正常，尚未正式发布。

## 2026-11-10 主管逐级查找（仅后端更新）

用户确认发起人为刘毅明，并选择“逐级查找最近上级部门的有效主管”。Auth 组织版本 5179 中，刘毅明直属产品组未配置主管，上一级产品部的有效主管为谢佳文。审批节点现按每条所属部门链从本部门逐级向上查找，在最近一个有有效主管的层级停止，保留同层多人顺序、跨部门去重，排除本人和不在有效目录内的人员。父部门缺失、未启用或层级循环时不跨越边界；全部找不到仍返回 422。原执行节点规则和既有申请快照保留。

本次仅变更 `organization.py`、`repositories.py`、`services.py`，通过独立 `approvalManagerUserIds` 传递审批主管，添加 `test_department_manager_chain.py` 的 11 项验证。基于运行中的已验证镜像构建增量候选，只复制上述文件与新增测试，不带入其他源码变更。独立 PostgreSQL 上全部 80 项测试断言通过；首次结束时已有并发测试的连接导致清理库报错，随后以 `--keepdb` 复验 80 项通过且退出码为 0，最后删除本次隔离容器、网络与 tmpfs 测试库。覆盖最近层停止、本人／不可用主管跳过、多部门、多主管、兼容字段、循环／缺失父级、伪造字段、有效代理身份、预览无写入、提交重新解析、历史快照不变及原应用权限。

更新前后均通过只读真实组织核验，刘毅明解析为谢佳文，未代用户提交真实申请、未修改组织数据。运行镜像为 `sha256:5008b139008217beead8c30d44855d5a2d00f94378799f7d2b0dd51e9aea5f91`，审批后端 healthy、API readiness 为 200、未登录目录请求为 401，统一预览健康检查正常。数据库备份经 `pg_restore --list` 校验；备份、原镜像、回滚配置及结果记录位于 `.runtime/form-designer-manager-chain-20261110/`。未执行数据库迁移，前端继续预览、未正式发布。

## 2026-11-10 查看申请布局与成员显示修正（预览）

用户反馈查看申请时仍呈现旧弹窗尺寸。本次将填写页的桌面抽屉内容样式提取为审批 App 内共用规则，同时用于查看申请和处理任务：正文占满面板，标题与底部操作栏固定，长内容在正文内滚动，字段随抽屉实际宽度在单列与双列之间切换。保留默认半屏和拖动扩展方式，不修改共享抽屉组件，手机与工作台内联布局保留原行为。

申请详情的成员字段改为通过人员目录与申请人／任务处理人姓名快照显示名称，支持单人和多人，无法匹配时保留原值；普通文本和数值不做人员转换。仅修正只读展示，不修改申请数据。

前端构建与 TypeScript 检查通过，`platform-integration.browser.test.mjs` 全部 27 项通过。新增 1440／1024／390px 查看页检查，覆盖铺满尺寸、键盘伸缩、窄宽换列、正文滚动与固定头尾、目录及历史快照姓名、未知成员和普通文本回退、零值、只读字段，以及取消撤回和关闭不写入；处理任务检查同步验证内容尺寸。浏览器全部使用隔离 API，未改动生产业务数据。

已人工检查桌面和手机截图：`frontend/artifacts/platform-integration/application-detail-1440.png`、`application-detail-1024.png`、`application-detail-390.png`。桌面截图为测试通过 End 键展开后的状态，默认仍为半屏。统一预览健康检查正常，本次仅更新前端预览，未更新后端或正式发布前端。

## 2026-11-10 未配置标题的默认规则与旧记录显示（仅后端更新）

用户反馈无标题表单的申请列表显示“产品部”，并确认旧记录显示一并修正。原实现从第一个非空字段生成标题，未使用页面设置中已有的默认／自定义规则。新增 `titles.py` 统一从已发布表单名称、有效发起人姓名和标题设置生成标题；默认及空自定义标题均为“发起人发起的表单名称”，支持已有界面说明的 `{{申请人}}`、`{{页面名称}}`，仅替换这两个变量，不解析字段值或执行模板代码。生成结果截取至 200 字，表单名缺省时使用已发布流程名。

新申请在 JSON 快照保存 `titleVersion: 1` 与生成标题，提交记录与流程实例一致。旧申请在各读取路径使用其自身快照修正显示，覆盖审批摘要／详情、我发起的、待办、处理历史、工作流实例及调用审批摘要的门户首页；不批量更新历史数据库、不改申请内容。快照或必要姓名缺失时保留原标题，避免套用今日编辑的表单配置。独立数据管理记录的手工标题不受影响。

基于运行中的主管逐级查找镜像仅叠加 `services.py`、`handlers.py`、`titles.py` 及新增 `test_application_titles.py`，确认这四个文件与工作区一致。隔离 PostgreSQL 中全部 89 项后端检查通过，其中新增 9 项覆盖默认／空自定义、固定与变量标题、200 字限制、单次变量替换、有效代理身份、隐藏字段隔离、旧记录各读取入口一致、快照稳定、无写入及原可见性。初轮发现不完整历史快照会生成无意义标题，补充兼容保护后全量复验通过；测试使用 `--keepdb`，结束后清理本次隔离容器与临时数据库。

备份经 `pg_restore --list` 校验后仅更新审批后端，镜像为 `sha256:7ce98d79cd66d9314036d32b5aab105116035ce528a9bc95315bba2ffc931572`；无需数据库迁移。运行记录、数据库备份及回滚配置位于 `.runtime/form-designer-titles-20261110/`，`result.json` 为 `ok: true`、`frontendPublished: false`。更新后只读核验刘毅明的一条存储标题为“产品部”的旧记录，审批列表、详情和本人申请列表一致显示“刘毅明发起的测试申请”，再次读取原始记录确认没有改写。后端 healthy、readiness 为 200、未登录目录请求为 401，统一前端预览健康正常；前端继续预览，未正式发布。
