# 需求详情关联项目跳转（2026-11-26）

发布状态更新：已于北京时间 **2026-11-26 12:59:30** 随开发管理全部待发布更改正式上线，配套后端与迁移已完成。下文保留当时预览阶段的验证边界；当前状态见[正式发布记录](all-unpublished-release-20261126.md)。

状态：统一前端预览；正式发布另行执行。

预览入口：<https://oa.hzmaijie.com:4433/__preview/start?app=dev-management>。沿用正常登录、生产 API 和现有权限，不放开访问范围。

## 改动

桌面硬件／软件需求详情的关联项目整行使用原生链接；编辑态只将项目名称设为链接，旁边的取消关联操作保留独立。共享链接组件提供明确的“查看项目：项目名称”可访问名称、键盘焦点、Enter 打开及原生新窗口行为。手机使用原展示，不增加入口。

普通点击由需求工作区调用原离开保护，处理当前草稿、待解除关联、提交及内嵌需求详情。继续编辑保留输入；保存失败保留需求；保存成功或放弃修改后，复用 App 导航和现有 `openProjectDetail` 打开对应项目。排期内嵌详情转发同一入口。原项目详情服务继续独立校验读取权限，403／404 沿用“项目详情不存在或无权访问”提示。

项目详情 URL 保留 `projectId`／`stageId`，浏览器返回需求页面时关闭已缓存的桌面项目抽屉并停止旧详情请求。该清理仅用于桌面常规项目工作区，手机和内嵌项目详情保持原行为。没有新增后端接口、权限、数据库迁移或真实业务写入。

## 验证

- 新增真实 App 外壳浏览器回归 12 个子用例（含父测试为 13/13）通过：1440×960、1024×768 的硬件及软件需求、多项目点击定位、编码区点击、键盘 Enter、返回页面；两类需求的草稿继续编辑／不保存／保存后跳转；只读身份下 403／404；排期内嵌两类需求；390px 手机展示及无横向溢出。
- 相关单元测试 14/14 通过：项目详情 URL、显式关闭与未保存保护、页面加载状态。
- 前端验证构建通过（25.70 秒），产物仅写入证据目录，不替换生产资源。
- 统一预览实际源站 `http://127.0.0.1:22001` 的同一组 12 个交互子用例通过（含父测试为 13/13），截图人工核对 1440 与 1024 两种尺寸的关联项目区域。原项目详情分享浏览器回归 1/1 通过，覆盖复制、恢复与清理，`git diff --check -- apps/dev-management` 通过。

浏览器均在独立上下文拦截全部 `/api/` 请求，使用合成需求及项目数据。草稿保存仅操作测试响应，生产 API 写入为 0；未在生产修改需求、项目、附件或审计。新增测试未使用自动成功绕过真实组件的导航和保护逻辑。

直接访问预览源站的隔离上下文没有经过统一预览网关，初次复核各业务断言完成后均记录到开发专用 HMR 的 `WebSocket closed without opened.`。最终复核将 `/__preview/ws/dev-management` 开发热更新通道留在测试上下文中，业务页面和普通页面错误断言保持原样，完整通过；未修改应用 HMR 或网关配置。原分享套件初次冷启动超过其既有 5 秒页面加载时限，独立顺序复跑通过；未放宽用例超时或业务断言。这些测试环境边界不表示已经验证真实登录网关或生产写入。

## 复现与证据

仓库根目录执行：

```bash
node --test apps/dev-management/frontend/tests/requirement-project-navigation.browser.test.mjs
DEV_MANAGEMENT_NAVIGATION_PREVIEW=http://127.0.0.1:22001 node --test apps/dev-management/frontend/tests/requirement-project-navigation.browser.test.mjs
node --test apps/dev-management/frontend/tests/project-detail-share.browser.test.mjs
node --test apps/dev-management/frontend/src/components/product-development/project-detail-share.test.js apps/dev-management/frontend/src/components/modal-explicit-exit.test.js apps/dev-management/frontend/src/components/loading-state.test.js
npm --prefix apps/dev-management/frontend run build -- --outDir /usr/local/mj_program_platform/.codex-artifacts/requirement-project-navigation-20261126/build
git diff --check -- apps/dev-management
```

- `.codex-artifacts/requirement-project-navigation-{browser,preview,share,unit,build}-20261126.log`：验证日志。
- `.codex-artifacts/requirement-project-navigation-20261126/{hardware,software}-{1440,1024}.png`：关联项目区域截图。
- 同目录 `build/` 为验证构建，`preview-*-module.js` 为预览源站返回的组件及导航代码。

本次功能和预览交付完成，没有新增技术债务或临时业务方案。全量前端既有测试问题继续按 `TECHNICAL_DEBT.md` 的 `DM-TEST-20261125-01` 跟踪，本次相关专项通过不代表全量测试全绿。无待补的数据迁移或公共接口工作；正常后续为预览确认后按发布规范上线。
