# 资料管理隐藏合作产品目录（2026-11-26）

发布状态更新：已于北京时间 **2026-11-26 12:59:30** 随开发管理全部待发布更改正式上线，配套后端与迁移已完成。下文保留当时预览阶段的验证边界；当前状态见[正式发布记录](all-unpublished-release-20261126.md)。

状态：统一前端预览；本次未正式部署。

预览入口：<https://oa.hzmaijie.com:4433/__preview/start?app=dev-management>。沿用正常登录、业务权限及生产 API，不放开权限。

## 实现范围

在桌面断点（至少 768px）的资料管理专用目录中，合并实时产品、分类统计、历史版本摘要及分支快照后，过滤名称去除首尾空白后精确等于“合作设备”或“合作家具”的顶层产品域。整组下级分类、产品及历史入口一同隐藏；“合作设备配件”等其他名称、其他域内同名下级分类不受影响。

生产资料与开发资料共用过滤后的选择区。目录顺序、节点引用、展开状态及产品卡片保持原样；顶部数量汇总可见目录的既有分类计数，历史目录继续采用原分类计数规则。只在当前组件生成可见目录，不修改共享产品缓存、后端接口、权限、数据库或业务数据。自定义产品树及手机版本目录沿用原行为。

已保存的隐藏产品选择清空产品、主干、画布分支和持久化记录，回到原选择产品空状态，不自动选择其他产品。刷新或共享目录更新使当前产品进入隐藏域时，先保留现有工作区并调用原草稿、提交和上传离开保护：取消离开保留输入，确认放弃或上传结束／取消后清理失效选择。待处理草稿期间的刷新保留现有主干及画布数据。加载及异步恢复核对当前产品、请求序号和视图修订；延迟离开回调同时核对会话，防止旧响应恢复失效选择。

## 验证

- 目录及加载单元测试 22 项通过：精确匹配、空分类、完整后代、实时／统计／分支历史兜底、可见计数、不变性，以及原目录排序、展开持久化和加载缓存行为。
- 资料管理交互浏览器回归 16 个子用例通过（Node 含父测试为 17/17）：1440×960、1024×768 的两种资料页签、可见目录及计数、非隐藏产品选择、自定义产品隔离；实时／历史／已保存路径的隐藏选择恢复及目录失败；开发资料草稿取消／放弃、延迟版本响应、上传期间保留与取消后清理；生产资料主干草稿和原主干选择保护；手机保留合作域和原选择；原页签历史、刷新、165 条文件与 12 条上传记录的滚动回归。
- 自定义产品树维护 9 个浏览器子用例通过（Node 为 10/10），覆盖原维护表单、目录增删改移、排序／停用、权限、修订冲突、引用保护、草稿离开及身份切换。原版本加载 13 个浏览器子用例通过（Node 为 14/14），覆盖大目录按产品加载、缓存和刷新、旧响应隔离、历史摘要失败及重试、版本写入后状态、需求候选失败保留输入、桌面／手机和版本编辑。最终均完整通过；初次同时运行浏览器套件时出现个别空白启动超时，独立顺序复跑通过，无需放开业务断言。
- 最终前端 Vite 验证构建通过（24.91 秒），`git diff --check -- apps/dev-management` 通过。预览源站已返回包含本次过滤与选择清理代码的最新模块；截图人工核对两种桌面尺寸及手机布局。
- 统一预览实际 Vite 源站 `http://127.0.0.1:22001` 使用独立浏览器上下文拦截业务 API，验证两种桌面尺寸及 390×844 手机尺寸。桌面只显示可见目录，生产／开发资料页签可用，四类主干及上传入口正常；手机仍显示两个合作域。无缺失模块和横向溢出；生产 API 写入为 0。直接本机访问时每个上下文出现 1 条预览专用 HMR WebSocket 连接错误，单独记录，无业务页面错误。

浏览器用例均使用隔离的合成数据与接口响应，没有操作真实业务记录；预览连接生产 API 的实际权限和写入流程未在生产上测试。本次不改后端，不执行迁移、后端全量测试或全平台测试。既有前端全量单测问题继续按 `TECHNICAL_DEBT.md` 中 `DM-TEST-20261125-01` 跟踪，不视为本次全量通过。

## 复现及证据

仓库根目录执行：

```bash
node --test apps/dev-management/frontend/src/components/product-development/version-product-catalog.test.js apps/dev-management/frontend/src/components/product-development/version-product-loading.test.js
node --test apps/dev-management/frontend/tests/development-materials.browser.test.mjs
node --test apps/dev-management/frontend/tests/version-catalog-maintenance.browser.test.mjs
node --test apps/dev-management/frontend/tests/version-loading.browser.test.mjs
npm --prefix apps/dev-management/frontend run build -- --outDir /usr/local/mj_program_platform/.codex-artifacts/material-catalog-hidden-20261126/build
git diff --check -- apps/dev-management
```

构建产物仅用于验证，写入证据目录，不替换生产资源。正式发布另行执行生产配置预检及备份、构建、部署规范。

- `.codex-artifacts/material-catalog-hidden-{unit,browser,maintenance,loading,build}-20261126.log`：对应测试与构建日志。
- `.codex-artifacts/development-materials/hidden-cooperation-{1440,1024}-{生产资料,开发资料}.png`：真实 App 外壳的桌面截图。
- `.codex-artifacts/development-materials/hidden-cooperation-mobile-unchanged.png`：手机合作域保留截图。
- `.codex-artifacts/material-catalog-hidden-20261126/`：验证构建、预览源站验证脚本、JSON 结果及三种尺寸截图。

## 交付与后续

本次功能及预览交付完成，正式发布另行执行。没有新增技术债务或临时业务方案。未修改真实产品、版本、附件、文件关联或审计记录；没有需要延期的数据迁移或公共接口工作。正常后续优先级为预览确认后按发布流程上线。
