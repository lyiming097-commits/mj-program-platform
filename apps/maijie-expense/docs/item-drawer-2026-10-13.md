# 费用明细抽屉（2026-10-13）

用户要求直接沿用迈杰商城的抽屉样式，并支持拉出、收起动画和左右拖动宽度。

## 实现范围

只修改财务报销 App 源码。商城 `RouteDrawer.vue` 使用 Element Plus，报销没有该依赖，因而在共享 `PlatformDetailDrawer` 的焦点、遮罩和滚动锁定契约上适配商城的标题栏、蓝色竖条、关闭按钮、灰色内容区、阴影和拖动边缘，不跨 App 导入内部组件。未修改商城或共享组件源码。

桌面从右侧滑入和滑出（180ms），默认 86% 视口宽度，左侧拖动边缘连续调整到 520px–96% 视口宽度。支持左右键、Shift 加速、Home/End 和 Enter/双击恢复默认。内容按抽屉实际宽度排列为一、二或三列，长说明占整行；关闭后修改仍保存在申请表单，离开页面沿用未保存保护。手机保持原全宽抽屉。

二级 PDF 预览和附件移除确认打开时暂停下层抽屉的 Escape 和焦点限制。附件确认支持聚焦、Tab 限制和焦点归还；选框 Escape 仅关闭选框。修正表格 Enter 打开详情后，同次按键默认动作误触新获得焦点的关闭按钮。

## 验证

- Docker 前端生产构建成功；现有前端测试 126/126。
- 隔离浏览器检查 1440×960、1024×960、390×844：商城标题栏和初始宽度、双向动画、拖动到最小/最大宽度、跨遮罩拖动、键盘调宽、窄抽屉排版、焦点限制及归还、选框 Escape、真实 PDF 渲染、附件确认取消、保留修改和未保存导航保护；没有浏览器异常。
- 公共遮罩浏览器检查 9/9；CRM 桌面/手机 4/4；其他 App 代表检查 14/14；商城 Dialog/Drawer/MessageBox、工作台、权限、禁用遮罩关闭和 PDF 顶层预览检查通过。
- Manifest 检查通过（19 个 App，使用 `--skip-secrets`）；部署预检另外校验财务报销 Secret 权限。
- 全平台遮罩静态检查存在任务管理 `MindMapNode.vue:1406` 的既有直接关闭事件报错；本次报销源码没有静态违规，未修改任务管理源码。

以上浏览器业务、身份和 OCR 接口使用隔离 mock，没有读写生产业务数据。截图人工检查桌面默认/最窄宽度及手机样式。

验证脚本、日志和截图位于仓库 `.codex-artifacts/expense-item-drawer-20261013/`，重点文件为 `browser-candidate.log`、`browser-candidate/drawer-mall-style-1440.png`、`browser-candidate/drawer-narrow-1440.png` 和 `browser-candidate/unchanged-mobile.png`。

## 发布

2026-10-13 11:25（Asia/Shanghai）完成前端发布：

- Portal 实际运行入口：`/maijie-expense/release-20261013-item-drawer/`。
- 前端镜像：`sha256:fc8f5478d7ecd312324d59d0db6ccda5200a7d2c9360975f4c0171197b4ab4aa`。
- JS/CSS：`index-CB6IvpGv.js`、`index-vN7x0XhR.css`。
- 公网 `https://oa.hzmaijie.com:4433` 入口和资源字节/SHA-256 与候选及运行镜像一致；HTML `no-store, no-cache, must-revalidate`，哈希资源 immutable。
- 使用旧镜像真实静态文件和浏览器 HTTP 缓存保留上一版入口，再读取当前实际 Portal 路径，确认新入口加载新版抽屉、调宽控制、日期字段、OCR 汇总及 PDF 预览。没有使用 Playwright 路由禁用缓存；身份和业务接口由独立 HTTP fixture 提供。
- 后端、数据库及其他业务容器镜像和启动时间保持一致；Portal 使用同一镜像重启以重新绑定生成注册表；网关只重载既有配置。没有数据库迁移或业务数据操作。
- 构建上下文与当前 87 个前端源文件/配置逐字节相同；共享抽屉源文件与采用的既有已验证快照相同。

发布日志：`deploy.log`、`public-check.log`、`cache-regression.log`。钉钉原生客户端未手工验收；已模拟其旧入口缓存条件。已打开的编辑窗口保存后刷新或重开才切换版本，不强制刷新未保存或识别中的窗口。
