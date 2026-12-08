# 附件进度面板精简验收

时间：2026-11-26（北京时间）。范围：当前工作树的内部端、独立后台和校方桌面；未发布生产容器，未更新离线 HTML，未修改后端、数据库、Auth、网关或共享包。

## 最终结果

- 两端类型检查及 Vite 生产构建通过，构建产物分别位于 `/tmp/prototype-progress-school-build` 和 `/tmp/prototype-progress-internal-build`。
- 两端既有传输专项检查各 12 项通过，验证真实字节、未知／压缩长度、传输中断、取消、重试、上传无面板、保存结果待核对，以及 owner／身份清理和过期响应隔离。
- Chromium 使用实际 Vue 面板、预览、抽屉、详情模态组件及虚构附件核验。两端分别通过 1024×768、1440×960 和 390×844，共 6 组。
- HTML／文件夹打开和手动重载均只有一个任务；HTML 文档重建、文件夹跨页面跳转不重新登记。普通文字、图片预览、自动读取提议图片及上传不创建面板任务。
- 两档桌面测量结果一致：右边距 16px、底边距 80px、面板实际宽度 280px。切换共享抽屉及本工程详情模态时面板保持同一个 DOM 节点，位置不变。
- 核验面板与详情间 Tab／Shift+Tab、Esc 仅折叠、确认框 inert、采集期间隐藏、下载取消及浏览器保存交接；手机隐藏桌面面板。
- 浏览器样例没有未捕获错误，业务接口写请求数为 0。所有接口均隔离拦截，没有使用生产账号执行业务验收。

浏览器仅核验本次相关组件和流程；没有扩展为全系统权限或所有文件格式回归。其他格式不登记任务由统一格式判断和可见任务创建入口审查确认。

## 证据

- 脚本：`/tmp/prototype-progress-minimal.browser.mjs`
- 浏览器报告与截图：`/tmp/prototype-progress-browser/{school,internal}.json`、`{school,internal}-{1024,1440,390}.png`
- 浏览器日志：`/tmp/prototype-progress-{school,internal}-browser.log`
- 类型检查及构建日志：`/tmp/prototype-progress-{school,internal}-build.log`
- 传输检查日志：`/tmp/prototype-progress-{school,internal}-transfer.log`

## 统一预览

- 内部：https://oa.hzmaijie.com:4433/__preview/start?app=prototype-management
- 校方／独立后台：https://oa.hzmaijie.com:4433/__preview/start?app=prototype-proposal

统一预览服务处于 active 状态，读取当前前端工作树。正式系统仍运行原生产镜像。
