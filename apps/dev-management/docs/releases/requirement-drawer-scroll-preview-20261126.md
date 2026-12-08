# 硬件需求编辑抽屉滚动修复（2026-11-26）

状态：已进入统一前端预览，未正式发布。预览入口：<https://oa.hzmaijie.com:4433/__preview/start?app=dev-management>。

## 问题与修复

点击待审核需求的“通过并排期”或“修改”，以及普通需求的“编辑”后，正文中的隐藏必填说明和单选控件使用绝对定位，最近的定位祖先却是整个抽屉。它们绕过正文滚动边界，撑大允许滚动的外层；在标题处滚轮或正文到达底部时，会将标题、底部按钮和遮罩一起上移。

在 `RequirementsBoard.vue` 内仅给 `.product-drawer-body` 增加 `position:relative`，让隐藏控件的溢出归属正文滚动区域。标题和底部操作保持固定，正文继续纵向滚动；窄窗口继续横向浏览完整桌面抽屉。保留无障碍提示及键盘焦点，不删除隐藏控件、不裁切表单，也不更改审核接口、权限或共享抽屉组件。

## 验证

证据目录：`.codex-artifacts/requirement-review-scroll-fix-20261126/`。本次运行实际源码，不注入修复样式。

- `regression-before.log`：先在修复前运行新增的真实 App 回归断言，1440／1024／390px 均因外层纵向溢出失败；多余高度分别为 361／553／477px。保留这个预期失败日志用于证明测试能捕获原问题。
- `preview-regression.log`：统一预览源站真实 App 的审核与滚动回归 6/6 通过（含父测试）。覆盖 1440×960、1024×768、390×844 的标题滚轮、正文滚动至底后继续滚轮、隐藏单选控件键盘聚焦，以及窄窗口横向浏览；同时验证审核请求契约及旧后端保护。每个上下文拦截全部 `/api/`，写入只在模拟响应中发生，生产写入为 0。
- `entrances.log`、`measurements.json`：真实组件的“通过并排期”“修改”“普通编辑”三个入口 × 三种视口，共 9 个组合全部通过。外层滚动高度分别保持 960／768／844px，外层 `scrollTop` 始终为 0；正文滚轮后 `scrollTop` 为 500px，页面异常和写入请求均为 0。
- `pending-edit.log`：原商城待审核需求编辑完整套件 23/23 通过，覆盖审核、修改、失败重试、提交锁、权限、草稿离开保护及滚动中的必填错误提示。
- `build.log`：在线前端验证构建通过（21.51 秒），产物仅位于本次证据目录，未替换生产文件。
- `diff-check.log`：App 差异空白检查通过。

人工查看 `preview-review-edit-{1440,1024,390}.png`：正文滚动至下部后，标题和底部操作仍固定在视口上下边缘。390px 截图为横向滚动到右侧的位置，完整内容继续通过横向浏览访问。

## 复现命令

```bash
DEV_MANAGEMENT_REVIEW_PREVIEW=http://127.0.0.1:22001 DEV_MANAGEMENT_BROWSER_ARTIFACTS=/usr/local/mj_program_platform/.codex-artifacts/requirement-review-scroll-fix-20261126 node --test apps/dev-management/frontend/tests/requirement-review-split.browser.test.mjs
node --test apps/dev-management/frontend/tests/mall-pending-edit.browser.test.mjs
node .codex-artifacts/requirement-review-scroll-fix-20261126/verify-entrances.mjs
npm --prefix apps/dev-management/frontend run build -- --outDir /usr/local/mj_program_platform/.codex-artifacts/requirement-review-scroll-fix-20261126/build --emptyOutDir
git diff --check -- apps/dev-management
```

## 交付边界

修复及相关回归已完成，没有新增技术债务或临时业务方案。仅调整在线 App 源码，保留其他工作树修改；未生成离线 HTML，未修改数据库、生产业务数据或部署服务。尚未执行正式发布；正式上线后核对同样的编辑滚动行为即可，发布按平台既有流程处理。验证使用桌面 Chromium 的三种窗口尺寸，未单独执行实体设备或 Safari 验收。
