> 2026-11-23 结构与需求附件适配器及专属预览组件已移除。旧需求资源不启用缓存；学校／内部项目预览及其身份、范围校验保持。后文涉及需求组件的旧验收记录仅为历史说明。

# 附件预览内存缓存

两端桌面预览使用每应用、每标签页共享的原始 Blob 缓存。上限为 300 MiB（314,572,800 字节），命中更新使用顺序，累计超限淘汰最久未使用文件。等于上限可缓存，超过上限仍按原预览规则读取，但不保留，也不挤出其他文件。

缓存不写 localStorage、IndexedDB、Service Worker 或磁盘，不保存 iframe、对象 URL、转换后的 HTML 和运行状态。关闭预览释放解析结果及对象 URL，缓存原文件保留；刷新/关闭标签页自然释放。300 MiB 只统计缓存持有的文件字节，不是整个页面的内存上限。HTML 解析及脚本初始化时间不由本次缓存消除。

## 读取与身份边界

- 每次打开先以 `cache: no-store` 请求现有附件元数据接口。元数据失败、权限撤销、附件/版本/项目删除或上游故障时拒绝显示缓存，并移除该附件的缓存。
- 只有元数据复核成功才复用 Blob；按附件 ID、来源和 `project_scope=deleted` 隔离。当前大小、类型、已有校验摘要及对象归属变化会重新获取。内容大小与元数据不符时拒绝缓存。
- 内部仅适配学校 BFF 和内部原型 BFF 附件元数据。不能识别或不能可靠验证的地址继续原请求，不使用缓存；不恢复旧整数原型接口。
- 缓存按有效身份隔离，内部身份包含代理操作者；退出、会话失效、身份或已知权限变化清空缓存并取消在途读取。令牌续期时间不参与身份键，普通续期保留缓存。
- 同一身份、来源、ID 和范围的内容下载合并；每个使用者各自请求元数据。一个关闭只取消自己的使用，最后一个取消后终止下载。身份变化和已取消请求的迟到结果不会进入缓存。
- “重新加载”和“重试预览”先移除缓存，再重新验证及下载，失败不回退旧文件。解析、图片/视频和 PDF 读取失败也移除对应缓存。
- 已知的项目、学校、账号及权限变更会清空池；其他人员在服务端撤销的权限由下次元数据请求重新判断。缓存不扩大下载权限或预览沙箱能力。
- 手机保持原读取分支，不使用桌面缓存。源服务内容接口的 `private, no-store` 响应头保持原样。

## 实现位置

独立工程：`frontend/src/ui/preview-blob-cache.js` 为无框架缓存核心，`frontend/src/services/preview-cache.js` 接入元数据和内容 API，桌面 `DesktopAttachmentPreview.vue` 使用。`auth-state.ts` 和 auth store 负责生命周期失效。

内部工程在 `apps/prototype-management/frontend/src/` 维护本地 `preview-blob-cache.js`、`preview-cache.js`，接入 `PrototypePreviewDialog.vue` 及需求附件 `ProductAttachmentPreview.vue`；`session.js`、`api.js` 和设置权限保存处理已知失效。两工程各自维护实现，不跨工程导入、不修改共享平台包。

## 验证与交付

核心回归：两端 `node --test tests/preview-blob-cache.test.mjs`，每端 14 项，覆盖实际 Blob 的 300 MiB/超一字节、累计淘汰、元数据变化、失败无回退、并发取消、身份变化及迟到响应。

实际组件：`tests/prototype-preview-component.browser.test.mjs`，覆盖关闭释放、重新打开只请求元数据、强制重载、403/404/503、失败重试、身份切换、前轮初始化误报、键盘焦点、1024×768 和 390×844。真实适配器：`tests/preview-cache-adapter.browser.test.mjs`，覆盖校方/查看身份、范围隔离、摘要变化、普通续期和内部需求实际文本预览。

浏览器命令需指定本机 Playwright 模块与 Chromium：

```sh
PLAYWRIGHT_TEST_MODULE=/home/h3c/.npm/_npx/420ff84f11983ee5/node_modules/@playwright/test \
CHROMIUM_EXECUTABLE_PATH=/home/h3c/.cache/ms-playwright/chromium-1228/chrome-linux64/chrome \
node --test tests/prototype-preview-component.browser.test.mjs tests/preview-cache-adapter.browser.test.mjs
```

只运行源码开发预览，不更新生产容器、不修改 API/模型/数据库。业务请求由浏览器脚本隔离拦截，生产无验收写入。开发入口（需使用既有登录权限）：

- 独立管理/校方：`http://172.16.100.21:5173/`
- 内部平台：`http://172.16.100.21:5197/prototype-management/`

详细验收日志、约 71 MB 实际原型和两档桌面截图位于 `/tmp/preview-cache-*`，汇总见 `/tmp/preview-cache-verification.json`。后续发布仅涉及两个前端；本轮与前轮预览初始化修复一并保留在源码中，尚未发布生产。


### 本轮结果（2026-11-23）

- 两端类型检查、生产构建通过；缓存核心各 14 项通过。实际组件及适配器浏览器测试：独立端 19 项、内部端 21 项通过（均含套件节点）。
- 74,909,530 字节原型，两端 × 1440×960/1024×768 共 4 项通过：首次打开及关闭后再次打开只下载一次文件，重新验证元数据；菜单可用，上层取消/成功提交提议均保留 iframe、导航及临时输入；关闭后不保留原运行状态。
- 整应用预览上层提议 4 项、相同身份会话刷新 2 项、390×844 手机 2 项回归通过。新增/修改提议请求均由隔离浏览器 mock 接收，未写入业务服务。
- 同时修正两端任务清理监听：按各身份/权限字段比较，周期校验返回同值的新对象不再取消正在解析的预览；真实身份变化仍清理。
- 两个开发预览模块 HTTP 200。全部为源码及热开发交付，生产容器未更新。
