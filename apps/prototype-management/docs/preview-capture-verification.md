# 原型预览采集验收记录

日期：2026-11-23。仅开发源码及开发页面，未更新生产容器、网关和数据库。

## 构建与测试结果

| 检查 | 独立端 | 内部端 |
| --- | --- | --- |
| 现有类型检查 | `npm run typecheck` 通过 | `npm run typecheck:school` 通过 |
| 生产构建（仅本地产物） | `npm run build` 通过 | `npm run build` 通过 |
| `screen-capture.browser.test.mjs` | 9/9 | 9/9 |
| `prototype-preview-component.browser.test.mjs` | 19/19 | 19/19 |
| `attachment-transfer.test.mjs` | 12/12 | 12/12 |
| 页面流程 | 两端合计 40 项通过 | 同左 |

媒体及预览测试计数包含 node:test 父用例；媒体文件使用真实 Canvas、MediaRecorder 和浏览器解码器，覆盖 PNG 实际像素及尺寸、WebM 有限时长和播放定位。时长与大小上限通过注入短阈值验证同一路径，没有等待五分钟或生成百兆验收文件。大小边界与编码器异常用可控 recorder 验证；正常录像由真实编码器生成。另覆盖浏览器先停止编码器、后发送轨道结束事件的顺序，避免重复 stop 异常。

页面测试通过 Playwright 拦截全部业务接口，使用隔离身份和响应；没有写入生产或开发业务库。覆盖 1024×768、1440×960 和 390×844，含独立管理员、关联查看／编辑、内部仅自动查看／应用查看／编辑／管理员及校方账号。

## 页面流程覆盖

- 学校／内部项目截屏自动带入 PNG；主动提交前没有上传；预选项目版本、更换项目版本、附件移除、连续采集及实际 multipart 文件提交。
- 未保存确认的继续编辑及放弃；409 保留正文与附件，重试成功仅关闭上层表单。
- 录屏计时、结束、取消、浏览器停止共享，禁用重载及关闭、Esc 不误关、beforeunload 保护，录制时 iframe 仍可点击和填写。
- 分享拒绝、取消尚未返回的选择器、迟到共享停止；生成后的网络错误／权限失效保留本地结果，支持重新打开及丢弃。
- 身份变化及缩小为手机宽度停止轨道，旧回调不重新打开表单；手机无采集入口和新增页面溢出。
- HTML iframe 实例、导航和输入不变，PDF 页码、图片缩放、CSV 预览不变，附件没有重新下载；焦点回到实际采集触发按钮，表单 Tab 循环正常。
- 草稿、删除版本、回收站、架构图及其他附件无采集入口；校方原型预览仍无系统下载按钮。
- 预览未就绪禁用采集；不支持及非安全上下文解释原因，手动新增和上传继续可用。

## 原生共享补充验收

Linux Chromium **149.0.7827.55**，Xvfb 有界面浏览器，localhost 安全上下文；使用浏览器原生 `getDisplayMedia` 与实际标签页共享，启动参数自动确认当前标签页选择器，未替换媒体采集 API。

- 原生 PNG：35,888 字节。
- 原生 VP8 WebM：14,578 字节，补齐时长 1.5769 秒，成功定位到 0.5 秒并可播放。
- 请求仅画面，未申请麦克风和摄像头。

本次未在 Windows／macOS 操作系统权限弹窗、Firefox／Safari、用户手动选择窗口或整屏的交互上做人工实机验收；这些场景须在目标设备补充检查。实现按实际所选流的完整宽高采集，不裁切 iframe 区域。

## 证据和运行方式

所有临时脚本、截图和日志都在 `/tmp`：

- 汇总：`/tmp/preview-capture-verification.json`。
- 主流程：`/tmp/preview-capture.browser.mjs`、`/tmp/preview-capture-browser/`、`/tmp/preview-capture-browser.log`（21 项）。
- 补充流程：`/tmp/preview-capture-extra.browser.mjs`、`/tmp/preview-capture-extra/`、`/tmp/preview-capture-extra.log`（17 项）。
- 能力降级：`/tmp/preview-capture-capability.browser.mjs`、`/tmp/preview-capture-capability/`、`/tmp/preview-capture-capability.log`（2 项）。
- 原生共享：`/tmp/preview-capture-native.mjs`、`/tmp/preview-capture-native.json`、`/tmp/preview-capture-native.png`。
- 构建：`/tmp/preview-capture-{source,internal}-build.log`；类型检查：独立端含于 build 日志，内部为 `/tmp/preview-capture-internal-typecheck.log`。
- 持久测试输出：`/tmp/preview-capture-{source,internal}-media-tests.log`、`/tmp/preview-capture-{source,internal}-preview-tests.log`、`/tmp/preview-capture-{source,internal}-transfer.log`。

媒体及实际预览组件测试可在各工程 frontend 目录执行：

```sh
PLAYWRIGHT_TEST_MODULE=/tmp/mj-mall-viewport-tools/node_modules/playwright/test CHROMIUM_EXECUTABLE_PATH=/home/h3c/.cache/ms-playwright/chromium-1228/chrome-linux64/chrome node --test tests/screen-capture.browser.test.mjs
PLAYWRIGHT_TEST_MODULE=/tmp/mj-mall-viewport-tools/node_modules/playwright/test CHROMIUM_EXECUTABLE_PATH=/home/h3c/.cache/ms-playwright/chromium-1228/chrome-linux64/chrome node --test tests/prototype-preview-component.browser.test.mjs
node --test tests/attachment-transfer.test.mjs
```

新建的采集模块及控件两端副本一致，目标目录 `git diff --check` 通过。原有构建大分包提示仍存在，构建成功。

开发地址、安全上下文和 SSH 转发方式见 [使用与开发说明](preview-capture.md)。


## 2026-11-23 内置浏览器拒绝提示修复

新增错误分流、内置浏览器兼容提示及复制页面地址入口，未更新生产容器、网关或数据库。使用及限制见 [内置浏览器兼容处理](preview-capture-embedded-browser.md)。

- 两端类型检查与生产构建通过；采集浏览器测试各 12/12（含父用例）。
- 新增页面用例 8 项通过：1024 钉钉直接拒绝且保留预览导航／输入，1440 企业微信缺少接口及剪贴板失败时手动复制，微信具备能力时正常采集，普通浏览器拒绝后重试。
- 原采集页面流程 21 项逐项通过，包含两档桌面、校方原型仅预览限制、409、连续新增、未保存和手机 390×844 回归。首次批量执行中内部 1440 连续采集的取消确认等待出现一次超时；该场景单独重跑通过，其余场景继续执行通过。未将此记录为真实客户端原生选择器验收。
- 原生 Chromium 149 标签页共享复验：PNG 35,888 字节，WebM 14,075 字节、时长 1.6965 秒，可定位到 0.5 秒；Xvfb 自动确认原生选择器，未替换 getDisplayMedia。
- 新增 UI 用例模拟 UA、接口拒绝及剪贴板失败，没有实机验证钉钉、微信或企业微信；无法保证宿主客户端提供原生共享选择器。

汇总 `/tmp/preview-capture-embedded-verification.json`；页面截图 `/tmp/preview-capture-embedded/`；回归日志 `/tmp/preview-capture-embedded-regression*.log`；原生记录 `/tmp/preview-capture-embedded-native.json`；类型构建及测试日志 `/tmp/preview-capture-embedded-{source,internal}-{build,tests}.log`。
