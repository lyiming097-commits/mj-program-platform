# 待提交单据删除（2026-10-13）

桌面“我的单据”在待提交状态旁提供垃圾桶图标，删除前复用公共 `PlatformConfirmDialog` 确认单号及费用明细、附件一并删除。删除成功刷新当前分页，删除末页最后一条时返回有效页；失败保留单据和确认窗口，显示服务端原因并允许重试。保留原有七列表格及手机入口、布局和交互；抄送给我不提供删除。

## 规则及服务端保护

- 仅本人、当前状态 `draft`（待提交）、全部审批历史没有 `return`（退回）的单据可删除。平台白名单管理员没有删除他人单据的特殊入口或 API 权限。
- 打回状态为 `returned`（已退回），修改/保存仍保持已退回。历史退回记录不因重新提交或撤回清除；有过退回后再撤回成待提交也禁止删除。此类历史草稿显示禁用图标及原因。
- 未被退回过的撤回单据处于待提交，可以删除。审批中、财务审核、待付款、已完成、已付款和已退回禁止删除。
- `POST /api/maijie-expense/claims/<id>/delete` 要求正整数 `revision`。原有私有 API 身份、报销权限和请求来源校验继续生效；事务内按本人查询并锁定单据，重新校验状态、全部退回历史和版本。
- 单据和关联数据库记录在事务内删除；附件物理文件在事务提交后删除，回滚不移除原件。保存/删除使用同一行锁；旧版本删除无法抹掉新保存，已删除单据的旧保存/提交返回 409，不重建单据。
- 确认窗口支持完整遮罩点击、Escape、Tab/Shift+Tab、焦点归还；删除中禁用关闭、取消和重复确认，表格在窗口打开时不可操作。异步返回检查页面及身份，忽略离开页面后的回调。

## 验证

- 后端隔离 SQLite 相关套件 47/47，通过 Django 系统检查；`makemigrations --check --dry-run` 无模型变更。
- 后端隔离 PostgreSQL 套件 50/50，覆盖删除授权、白名单管理员越权、全部禁止状态、退回后保存、跨轮次退回历史、无退回撤回、缺失/旧版本、事务回滚、附件清理及六次真实保存/删除竞争；同时覆盖已有提交竞争、流程完整性、模块权限和写入来源检查。
- 前端单元测试 135/135；前端构建成功。候选源码与构建上下文逐项一致，候选后端镜像中的四个变更 Python 文件与源码一致。
- 浏览器 1440×960、1024×768 验证删除入口、禁止状态、历史退回禁用、公共确认样式、焦点、完整遮罩点击和跨界拖动、处理中保护、失败重试、请求方法及版本、条数更新、最后一条删除和抄送隔离；390×844 验证手机原有七列及无新增删除入口。未发现 pageerror。
- 公共遮罩回归 9/9；19 个 manifest 检查通过，该检查跳过 Secret，发布单独验证报销 Secret 文件权限。此次没有修改公共遮罩实现，也没有宣称全平台检查全过。
- 公网 HTML、JS、CSS 与候选和运行镜像一致，HTML 为 no-store，哈希资源 immutable；运行 Portal 发布路径正确。
- 真实 HTTP 缓存回归用上一版实际 HTML/静态文件和运行 Portal 的模块路径：旧入口确实从浏览器缓存复用，新路径加载新版本。新删除确认可打开，已退回行无删除入口；已有抽屉动画/缩放、PDF 画布、重复票据双原件比较、开票/发生日期、表格、分隔条仍通过。未使用 Playwright 路由模拟缓存。
- 业务、登录和 OCR API 均使用隔离夹具，没有读取或删除生产单据。发布前数据库备份属于运维操作，文件权限受限，未查看备份业务内容。未手工验收原生钉钉客户端；旧窗口需保存后重新打开/刷新，不强制刷新未保存或进行中的工作。

## 发布与范围

- Portal 路径：`/maijie-expense/release-20261013-draft-delete/`。
- 前端镜像：`sha256:d71dfd902edf4020c1db71e21a05b9927321c49958536e12d0d0de9726b9d4fc`。
- 后端镜像：`sha256:0ecaac21d7b1c86b3c5b7693156605bc11866577d815a2608b13ea80ea6f0f15`。
- 主 JS：`index-CC0BbtLy.js`；CSS：`index-w3vDttJ1.css`。
- 数据库备份：`backups/apps/maijie-expense/before-draft-delete-20261013.dump`；前后端均保留 `rollback-draft-delete-20261013` 镜像标签。

源码改动仅在本 App，前端复用上次已验证的公共 UI 构建快照；未修改商城、公共组件、Portal、Auth、根 Compose 或网关源文件。发布替换本 App 前后端及生成的本 App 入口，Portal 原镜像重绑 registry，网关原配置 reload。容器快照确认报销数据库、其它业务容器和网关镜像/启动时间未变，Portal 镜像未变；相关容器 healthy。

目标源码差异、日志和截图位于 `.codex-artifacts/expense-draft-delete-20261013/`。主要记录为 `postgres-tests.log`、`frontend-unit-verified.log`、`browser-verified.log`、`deployment.log`、`public-verification.log`、`entry-cache-regression.log`；截图包括 `browser/confirmation-1440.png`、`browser/confirmation-1024.png`、`browser/after-delete-1440.png`、`browser/mobile-preserved.png` 和 `cache-regression/released-draft-delete.png`。
