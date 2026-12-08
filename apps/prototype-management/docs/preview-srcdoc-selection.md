# srcdoc 内嵌原型元素选择

2026-11-27（北京时间）。内部平台、校方／独立后台同步交付源码；未发布生产。

## 修复与调用链

“测试 · V1.0.1”原型的右侧工作区由脚本动态赋值 `iframe.srcdoc` 生成。原选择器只登记文件夹的受控 HTML 子页面，没有安装到该内嵌文档；右侧点击直接进入原型业务处理，因此无法选择或评论。

- 两端单 HTML 和文件夹编译器共同使用 `preview-srcdoc.js` 延迟静态 `srcdoc`，在子页业务脚本之前登记并安装现有元素选择器。文件夹受控页面通过专用赋值方法加载，避免被当作普通 `srcdoc` 再次注入。
- 选择器覆盖 `.srcdoc`、大小写不敏感的 `setAttribute('srcdoc', ...)`、`innerHTML`、`outerHTML`、`insertAdjacentHTML`、模板克隆插入，以及 `document.open/write/writeln/close` 文档重建。HTML 字符串处理保留原文，仅改写 iframe 属性，跳过脚本、样式、注释和其他原始文本区域。
- 与已有文件夹页面合用最多五层的选择通道。超出深度保留原型内容和原生行为，不再安装选择通道。没有给内嵌 iframe 添加或删除 sandbox，也没有增加 `allow-same-origin`。
- 逐层转发模式、锁定、选取、角标点击、定位、焦点、Esc 和评论收起。评论开启时第一次原型点击仅收起发送；失败保留文字与原位置，底部普通提议草稿独立保留。
- 选框及角标绘制在元素所属文档内，响应滚动、尺寸及 DOM 变化。评论位置在每一层按 iframe 边框、内容偏移和缩放换算，最后由现有父页面桥接定位。
- 每次改写生成新的随机子页标识，文档重建递增代次；移除 iframe、重写、关闭时释放观察器、监听、绘制任务和待定位请求。拒绝非当前已登记窗口、错误来源、通道、启动标识、页面 token、子页标识或文档代次。
- 文件夹转换缓存版本升级为 `folder-compiler-v5`，避免复用缺少静态接入的旧转换结果。仍使用现有标签页内存预算，不缓存授权决定。

## 持久位置与兼容边界

继续使用 `PreviewAnchor.schema = 1`、`framePath` 和现有提议接口。每层仅保存 iframe 元素定位特征、逻辑路径与片段路由；`srcdoc` 的路径固定为 `@srcdoc`，不保存正文、临时 URL 或凭据。后端现有位置校验兼容该相对标识，不需要端点、模型或迁移。

重新打开后等待相应子页就绪再下发角标和定位；片段路由沿用原生 Hash 事件恢复。缺失或不能唯一匹配的元素、子页类型变化及移除均明确返回定位失败。`@srcdoc` 不会作为文件路径导航或读取。

外部 iframe、Data／Blob 页面不接入新通道。父子页面能否直接调用函数继续由浏览器原有来源与 sandbox 决定；本次既不替换原型函数，也不放开原先被浏览器禁止的访问。自带禁止脚本的内嵌 sandbox 继续禁止脚本。

## 针对性核验

全部业务写入使用隔离模拟 API；实际“测试”原型只使用本地只读副本，浏览器阻断外部请求，未向生产提交数据。

| 项目 | 结果与证据 |
| --- | --- |
| 实际 7.6 MB 原型副本 | 左右两侧均安装选择器；右侧选取不触发原型业务点击；保存的 `@srcdoc` 链可再次定位；无页面异常。`/tmp/prototype-element-picker-diagnosis/final-result.json`、`final-reproduction.png` |
| 两端实际 Vue 工作区 | Chromium 覆盖 1440×960、1024×768、390×844，右侧选择、外部点击收起发送、503 后保留与幂等重试、空白关闭、页签切换、底部文字／附件与原型输入保持。`/tmp/prototype-srcdoc-{source,internal}-integration.log` |
| srcdoc 隔离夹具 | 两端覆盖静态／动态入口、两层嵌套、五层上限、文档重建、属性替换、移除时取消定位、持久角标重开恢复及点击。DPR 1／2 下验证边框和 CSS 缩放坐标；旧 key、旧 token、过期命令及未登记来源被拒绝；Tab、Esc 与 Hash 定位通过。`frontend/tests/preview-srcdoc.browser.test.mjs` |
| 既有运行兼容性 | 文件夹受控嵌套选择与 HTML 运行、存储、历史导航、文档重建及隔离回归 25/25 通过。`/tmp/prototype-srcdoc-final-runtime.log` |
| 工程检查 | 两端类型检查、正常构建及本次文件差异检查通过。产物 `/tmp/prototype-srcdoc-{source,internal}-dist`；日志 `/tmp/prototype-srcdoc-*-build.log`。保留原有大分包提示 |

工作区截图位于 `/tmp/prototype-dismiss-send-browser/`。浏览器夹具是临时回环测试进程，结束后关闭；未恢复独立开发服务。

## 遗留、妥协与建议

- 本次功能遗留：无。生产发布及发布后的真实会话复核未执行，按本轮边界留待正式发布。
- 新增技术债务：无；未采用临时业务实现。既有 `TECHNICAL_DEBT.md` 中的导出取消事项保持原样。
- 风险与建议：不透明来源限制与五层通道上限继续生效。Chromium 隔离验收已完成，未将其表述为所有浏览器或生产在线验收。P1：在统一预览确认真实项目交互；获准发布后按既有发布流程复核，无需重新上传原型。
- 历史离线 HTML、后端、共享包、网关及生产容器均未修改。

开发预览：[内部端](https://oa.hzmaijie.com:4433/__preview/start?app=prototype-management) · [校方／独立后台](https://oa.hzmaijie.com:4433/__preview/start?app=prototype-proposal)
