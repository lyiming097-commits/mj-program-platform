# HTML 原型文档重建兼容修复

本轮为源码及热开发交付，未更新生产容器。适用于内部 `prototype-management`、独立管理后台及校方桌面的单 HTML 附件预览；手机原有预览分支保持现状。无 HTTP API、模型、数据库迁移、后端或网关变更。

## 原因与处理

《迈杰线上Ai自主学习平台2.0-完整单文件版.html》异步解压后调用 `document.open/write/close`。浏览器会清除当前 Window 与文档的事件监听，原型虽已显示，父页面的连通探测却收不到回应，约四秒后出现误报。已有慢初始化修复见 [preview-initialization-recovery.md](preview-initialization-recovery.md)。

运行时现在区分一次性兼容能力与可重复恢复的文档事件。仅在当前 iframe 首次安装存储、IndexedDB、锁、路由与资源映射；包装原生 `Document.prototype.open/write/writeln/close`，发生真实文档重建后恢复通信、加载、错误及键盘监听。沿用当前 iframe，不再次传输 HTML、不重放原型脚本。

包装保留原生 receiver、参数转换、返回值、异常与解析次序。其他 Document 的调用直接委派原生方法；正常 parser 流式写入及 parser 中无效果的 open 不增加文档代次。事件使用稳定函数引用，避免重复监听。重建本身对 DOM 和原型自有事件的影响仍遵循原生行为。

父组件分别跟踪启动、当前文档代次和加载完成状态。文档重建时重新显示当前文档的渲染反馈，重复 loaded 不重复完成任务；上层新增提议挂起预览交互时仍接收有效加载通知。关闭表单后不重新创建 iframe，保留原型导航及输入状态。

## 内部通信

- bootstrap 每次启动生成 bootId，init 必须匹配它；同一启动的重复 ready 仅传输一次 HTML。
- runtime 消息携带 bootId 和递增的 documentRevision，新增 rebuilding 通知；重建不会产生新的启动。
- 父组件校验当前 iframe Window、opaque origin、type、channel、bootId 和文档代次。新加载使用新 channel；探测和渲染计时器还绑定当前加载序号。旧文档及已退役启动的消息无效。
- 保留每次四秒、最多三次的探测。超时提示为“暂未收到原型页面响应，可继续等待或重新加载。”；合法 loaded/alive 到达后清除通信提示。
- 资源、脚本、策略及导航提示独立保存，通信恢复不清除真实错误。原型自行刷新会正常进行新的启动握手。

## 验证

先添加异步重建失败用例，原代码可复现连通提示未消失，记录见 `/tmp/preview-response-investigation/rebuild-before.log`；修复后通过。

| 检查 | 结果 |
| --- | --- |
| 两端真实 Vue 组件与运行时浏览器测试 | 各 40 项通过，含两个父测试，零失败 |
| 原生方法与重建 | 显式 open/write/close、隐式 write、writeln、连续重建、流式写入、参数转换及返回值、非法 receiver、外部 Document 均通过 |
| 消息及隔离 | 旧代次、旧启动、关闭/切换附件/身份变化、真实跳出与重载、脚本/CSP 错误、父页面/cookie/业务网络隔离通过 |
| 新增提议浮层 | 两端分别在 1440×960、1024×768 通过取消、未保存确认、409 保留输入、成功及连续新增、原 iframe/导航/输入与焦点保留，共四组 |
| 校方真实页面 | 1440×960、1024×768 通过异步重建、预览中新增及输入保留；390×844 通过原手机预览、交互、关闭及无原型下载入口 |
| 真实 AI 学习平台文件 | 55,170,425 字节，两端各两档桌面尺寸，共四组；documentRevision 从 0 到 1，重新 loaded/alive，无通信误报或脚本异常 |
| 真实智慧教室大文件 | 74,909,530 字节，两端各两档桌面尺寸，共四组；流式写入保持代次 0，无通信误报或脚本异常 |
| 编译产物 | 两端真实生产构建各一组重建预览通过 |
| 两端类型检查、生产构建 | 通过，构建输出仅放 /tmp |

浏览器为 Chromium 149.0.7827.55。内部测试同时加载现行预览网关 CSP。所有业务接口使用隔离/mock 响应；真实文件使用本地只读副本，未写入生产验收数据。临时脚本、日志、JSON、截图和构建位于 `/tmp/preview-response-investigation/`，汇总为 `verification.json`。截图包括 `fixed-ai-*-probe.png`、`fixed-classroom-*-probe.png`、`school-*.png` 及 `proposal-regression/`。

可复跑的测试保存在两端各自 `frontend/tests/prototype-preview-runtime.browser.test.mjs` 和 `prototype-preview-component.browser.test.mjs`，通过 Node test runner 执行；可使用 `PLAYWRIGHT_TEST_MODULE`、`CHROMIUM_EXECUTABLE_PATH` 指定本机浏览器依赖。内部运行时测试额外使用 `PREVIEW_GATEWAY_POLICY_FILE` 指定策略文件。

### 保留的提示与验证边界

AI 学习平台重建后的 HTML 自带 base 标签，仍会触发现有 `base-uri 'none'` 策略提示。这是独立的真实隔离提示，不能因通信恢复而隐藏。此次没有放宽 sandbox、CSP、业务接口隔离或校方原型仅预览规则。

恢复点在原生文档方法返回后。隐式 write 内、原生调用尚未返回时同步触发的内联脚本错误存在浏览器监听清除窗口；本轮没有改写原型字符串、提前调用 open 或改变脚本解析顺序来覆盖该极短窗口。方法返回后的错误、显式 open 后写入的错误和 CSP 异步事件已验证可捕获。

未完成钉钉桌面浏览器及真实手机设备验证；390×844 为 Chromium 视口回归，不代替实机结果。大型单文件的解压、解析时间仍取决于原型代码、文件体积和设备性能，本次不承诺消除原型自身加载耗时。

## 开发访问与后续发布

- 独立端：`http://172.16.100.21:5173/`
- 内部端：`http://172.16.100.21:5197/prototype-management/`

使用现有授权账号访问；链接本身不授予权限。后续发布仅涉及两个前端容器，须将父组件、bootstrap 与 runtime 一并发布并保留当前镜像用于回退，旧浏览器页签刷新后使用新协议。无需重启后端、数据库或修改网关。本轮未执行生产发布。
