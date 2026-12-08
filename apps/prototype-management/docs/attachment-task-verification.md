# 附件任务面板验收记录

日期：2026-11-23。范围为两端前端源码、热开发页面及隔离验收；没有更新生产容器或写入生产业务数据。

## 检查结果

| 检查 | 结果 |
| --- | --- |
| 独立前端 `npm run typecheck`、生产构建 | 通过 |
| 内部前端 `npm run typecheck:school`、生产构建 | 通过 |
| 独立传输与预览缓存测试 | 27 项通过 |
| 内部传输、需求队列、认证恢复与缓存测试 | 31 项通过 |
| 原有实际 HTML 预览组件回归 | 两端分别 15 项通过 |
| 真实缓存／会话适配回归 | 独立端 4 项、内部端 6 项通过 |
| 新任务面板 Playwright | 两端均通过 1024×768、1440×960、390×844 |
| 实际独立版本表单 | 字段失败重试、断网后待核对、409 保留输入三组通过 |
| 热开发页面 | 两个访问地址均返回 HTTP 200 |

生产构建仍有原有大块资源提示，构建成功。输出目录为 `/tmp/attachment-progress-standalone-build/` 和 `/tmp/attachment-progress-internal-build/`。

## 已验证行为

- 使用本地隔离 HTTP 响应验证真实 XHR PATCH，传输完成后保留“服务器保存中”，直到业务响应才成功；字段错误通过原调用重新校验后重试。
- 压缩／未知长度响应不生成百分比；按流读取、截断失败、取消连接、身份清理及迟到成功均有传输状态测试。
- 浏览器 AbortError 的旧式编号 20 不作为 HTTP 状态码；已发送请求被中断后必须核对，不能从面板直接重放。服务器处理阶段没有取消按钮。
- 需求队列与全局面板使用同一任务，串行执行、完成通知一次；排队取消保留文件供重试；身份清理后不应用旧结果。
- 实际附件下载交给浏览器，名称及反馈正确；下载元数据等待和内容等待均可取消。
- HTML、PDF、图片、视频、DOCX、XLSX、CSV 和文本实际渲染就绪后结束任务。预览关闭、取消及重载隔离过期结果，重试不打开业务详情。
- 并发任务、折叠、清理、原生进度条、Tab／Shift+Tab、HTML iframe 边界跳焦点、面板内 Esc 及确认框暂停交互通过；面板不抢焦点，HTML 输入内容保持。
- 校方原型预览无下载按钮；390px 不显示新任务面板，原有预览仍可操作。
- 版本保存失败和 409 保留日志及待上传文件；不确定结果提供在新页面核对原记录的链接，当前表单继续保留输入并阻止重复提交。

浏览器使用真实 Vue 组件、前端认证适配及本地隔离 HTTP 夹具，业务读取返回拦截数据；没有向生产提交验收记录。本轮未更改业务权限及后端接口，未重新执行后端权限矩阵或数据库迁移验收。

## 证据

- `/tmp/attachment-progress-standalone-unit.log`
- `/tmp/attachment-progress-internal-unit.log`
- `/tmp/attachment-progress-standalone-typecheck.log`
- `/tmp/attachment-progress-internal-typecheck.log`
- `/tmp/attachment-progress-standalone-build.log`
- `/tmp/attachment-progress-internal-build.log`
- `/tmp/attachment-progress-standalone-browser.log`
- `/tmp/attachment-progress-internal-browser.log`
- `/tmp/attachment-progress-forms-browser.log`
- `/tmp/attachment-progress-standalone-session-browser.log`
- `/tmp/attachment-progress-internal-session-browser.log`
- `/tmp/attachment-preview-standalone-regression.log`
- `/tmp/attachment-preview-internal-regression.log`
- `/tmp/attachment-progress-screenshots/`

开发地址及维护方式见 [附件任务说明](attachment-task-progress.md)。后续生产发布仅涉及两个前端镜像，需另行安排。
