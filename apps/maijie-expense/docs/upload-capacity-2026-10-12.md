# 取消报销费用条数和整批上传大小限制

2026-10-12（上海时间）。用户要求取消费用条数和上传总大小限制，并明确
只调整报销模块，不影响其他模块。本轮已修复及发布。

## 改动

- 前端取消每单 100 条及单次上传 60MB 的检查；保留单文件 20MB 检查，
  对应提示只显示单文件要求。
- Excel 导入取消超过 100 条时跳过后续行的逻辑；分页仍为每页 20 条。
  模板最初 100 行的格式预设不构成导入上限，实际读取全部填写行。
- 后端取消 `MAX_ITEMS` 及 `MAX_TOTAL_UPLOAD_SIZE`。费用仍须为数组，
  附件格式、内容、单文件大小、费用关联、权限与提交业务校验保留。
- 报销 Django 设置取消聚合请求数据大小及 multipart 文件数量限制；
  `FILE_UPLOAD_MAX_MEMORY_SIZE` 保留 4 MiB，大文件继续使用临时磁盘文件。
- 报销 manifest 的 API 路由显式设置 `clientMaxBodySize: "0"`；Nginx
  用此取值取消该路由的请求体上限。平台原先只接受正数，本轮对
  `platform_runtime/app_registry.py` 的校验补充标准值 `0`，没有修改
  其它模块的 manifest、默认值、权限或业务代码。对应回归确认整份生成
  网关配置只改变报销 API 的一条指令，并仍拒绝非法值和指令注入。

## 验证

- 前后端正式候选构建通过，Vite 大包体积提示不影响构建结果。
- 前端现有 116 项测试通过。
- 5 项后端测试通过：121 条费用及 121 个真实 multipart 文件保存/提交完整；
  65 MiB（5×13 MiB）实际 multipart 请求通过且附件落盘大小正确；
  单文件超过 20 MiB 和非数组费用仍拒绝；既有草稿重存保留附件的回归通过。
  使用内存 SQLite、隔离媒体目录和组织 mock，容器禁用网络，无生产数据。
- 平台注册表 35 项测试：34 项通过、1 项 Windows ACL 检查按环境跳过。
  `appctl.py check --skip-secrets` 校验 19 个 manifest 和运行模型通过，
  报销 Secret 文件权限单独校验通过；未读取或输出 Secret 内容。
- 候选 Nginx 完整配置语法检查通过；保留既有变量哈希容量提示。
- 候选及已部署外网资源的隔离浏览器回归通过：1440 宽度上传 121 张票据、
  导入 121 条 Excel，再追加一张票据，共 243 条费用、122 个附件，分页末尾
  记录可见，保存 FormData 不截断；1024 宽度 101 条/101 个附件通过；
  390 手机检查既有入口、布局、上传和保存。65 MiB 批次全部完成识别并进入
  保存 FormData，单文件 20 MiB 检查有效。OCR、会话、保存接口全 mock，
  无业务记录读取/写入，无页面运行错误。
- 真实外网报销保存端点接收一份无身份的 65 MiB 合成请求并返回
  `401 MISSING_AUTH_TOKEN`，证明外层链路没有以 413 拦截，且身份校验
  在解析/创建报销记录前拒绝请求。没有使用真实账号上传测试业务数据。
- 上线后 Django check、readiness、未登录访问拒绝、HTML no-store、
  HTML/JS/CSS/PDF 资源与镜像哈希一致性检查通过。
- 真实 HTTP 缓存回归先保留旧入口并复现上传 101 个文件的旧上限提示，
  再使用实际发布的新入口绕过旧缓存，确认 101 条完整生成。无 Playwright
  路由拦截；本地 HTTP 夹具提供业务/会话接口，静态文件来自真实旧/新镜像。
  模拟钉钉 UA 和内嵌环境，未在钉钉原生客户端人工验收。
- 候选服务/settings 源码与已验证工作树一致，旧/新迁移文件哈希相同，
  未新增模型或迁移。

## 只更新报销的发布范围

使用平台发布锁，从平台生成器构建候选配置，断言注册表仅改变报销入口和
revision，Nginx 仅把报销接口的 `64m` 改为 `0`，报销 Compose 服务及
其他路由完全一致。当前其它任务未发布的 Auth Secret/Compose 差异未发布。
报销 Secret 权限单独校验，未创建其它模块 Secret 或改动现有 Compose。

只重建报销前端、后端运行容器。为了保留其它模块的在途请求和运行进程，
校验后写入已挂载配置的同一 inode，并 fsync；Nginx 使用平滑 reload，
Portal 按请求读取新注册表，无需重启。发布前后所有其它运行平台容器
（含网关、门户和数据库）的镜像及启动时间快照完全相同。
旧配置、旧镜像保留，发布脚本包含回退流程。

启动新后端前已备份报销数据库并用 pg_restore --list 验证归档：
`backups/apps/maijie-expense/before-upload-limits-20261012.dump`（权限 600）。
备份不进入源码或应用包。

| 项目 | 已发布版本 |
| --- | --- |
| Portal 入口 | `/maijie-expense/release-20261012-upload/` |
| 前端镜像 | `sha256:2f44f9905b315e95f7bf5568fbea9b5a9b7d8b7d72f7d886bb2cef047eda0187` |
| 后端镜像 | `sha256:7a700e0c7bad7580c21ed916110264ca4d1e4a2cdc49433946b5254ed22bf4d0` |
| 主 JS/CSS | `index-B0mRXFCt.js` / `index-DwlX269O.css` |
| 前端回退标签 | `mj_program/maijie-expense-frontend:rollback-upload-limits-20261012` |
| 后端回退标签 | `mj_program/maijie-expense-backend:rollback-upload-limits-20261012` |

验证、截图和发布证据：`.codex-artifacts/expense-upload-limits-20261012/`。
浏览器脚本：`frontend/scripts/upload-capacity.browser.mjs`，使用
`PLAYWRIGHT_MODULE`、`EXPENSE_TEST_ORIGIN`、`EXPENSE_TEST_ARTIFACT_DIR`；
可提供 `EXPENSE_TEST_WORKBOOK` 指向含 121 行的隔离 Excel 以检查实际导入。
大文件测试自动生成临时合成文件，并在结束后删除。

已有编辑窗口须先保存，再刷新整个钉钉应用或从工作台重新进入。
