# 区域采集与截图批注验收（2026-11-23）

## 验收方式

业务 API 通过 Playwright 隔离拦截，不向生产项目、提议或附件写入验收数据。采集单元测试使用真实 Canvas MediaStream 与 MediaRecorder，实际解码 PNG／WebM 核验像素、尺寸、时长及定位。原生共享验收使用 Linux Xvfb 下的浏览器当前标签页采集，通过浏览器测试启动参数自动接受原生来源选择，未替换 `getDisplayMedia`。

- Chromium 149.0.7827.55：两端原生共享、默认范围换算、截图批注确认、录像、提议带入及返回；另在 1024×768、设备倍率 2、页面缩放 125% 下核验范围和录像尺寸。
- Google Chrome 158.0.8127.36：官方发行包解压到 `/tmp`，两端原生共享、默认范围、PNG 带入及实际 WebM 播放／定位通过，未安装为系统软件。
- Microsoft Edge 155.0.4283.62：从官方发行包校验 SHA256 后解压到 `/tmp` 使用，未安装为系统软件；两端原生共享及实际录屏播放／定位通过。
- 窗口／整个屏幕选择、Windows／macOS 的操作系统授权仍需目标客户端人工核验。本次未宣称测试这些平台；钉钉／微信不支持采集时继续走现有失败说明和手动上传。

## 检查结果

| 项目 | 结果与证据 |
| --- | --- |
| 两端媒体测试 | 各 17 项通过；`/tmp/region-source-media-tests.log`、`/tmp/region-internal-media-tests.log` |
| 采集正确性 | 截图确认前已停止共享；裁剪尺寸、原图像素、红色批注像素正确；录像解码尺寸仅包含选区，播放定位及有限时长正确 |
| 生命周期 | 取消选择、取消批注、取消录像、迟到共享、浏览器停止共享、尺寸变化、时长及大小上限、编码失败均验证轨道释放和无重复结果 |
| 两端桌面 | 1024×768、1440×960，学校及内部项目；管理员、平台查看／编辑／管理、内部自动查看，以及独立校方身份按现有入口范围验证 |
| 编辑与错误 | 框选／移动／八向缩放／重新框选／坐标输入／键盘微调；画笔／箭头／矩形／中文文字／撤销／重做／清空；导出失败可重试、Esc 放弃确认、Tab 循环、导航离开确认及取消后保留批注 |
| 提议集成 | PNG／WebM 带入现有附件区，409 保留输入和附件，成功／取消返回原预览；URL、iframe 实例、导航及输入内容保持；权限复核网络失败保留本地结果，可重试 |
| 入口与终端 | 草稿、回收站、架构图、其他附件无采集入口；390×844 无新增入口；桌面采集中缩小为手机布局停止轨道及关闭选择层 |
| 两端类型与构建 | 独立 `npm run build`（含类型检查），内部 `npm run typecheck:school`、`npm run build`；日志 `/tmp/region-{source,internal}-build.log` |

主流程 16 组、附加失败与权限回归 4 组、批注导航保护 2 组均通过。导航脚本 `/tmp/preview-region-navigation.mjs`，报告 `/tmp/preview-region-capture-navigation/report.json`。

桌面主流程脚本 `/tmp/preview-region-capture.browser.mjs`，附加失败与权限回归脚本 `/tmp/preview-region-extra.mjs`；报告及截图分别位于 `/tmp/preview-region-capture-browser/`、`/tmp/preview-region-capture-extra/`。内部手机保留原有链接布局，不将其误认成桌面预览按钮。

原生共享证据：`/tmp/preview-region-native/result.json`、`/tmp/preview-region-native-dpr2/result.json`、`/tmp/preview-region-native-edge/result.json`、`/tmp/preview-region-native-chrome/result.json`；目录内保存实际 WebM、默认选区截图。Edge 启动时共享流曾短暂从 1440×960 调整至 1440×914，现先等待尺寸稳定再确认区域；录制中后续尺寸变化仍按规则结束。

附件任务面板在采集期间隐藏，结束／取消后恢复，避免遮挡编辑或进入录像。未调整列表、接口、认证、权限、数据库、手机布局、网关或生产容器。

开发访问说明见 [区域采集说明](preview-region-capture.md)。所有构建产物仅用于本地验证，未用于替换生产静态资源。
