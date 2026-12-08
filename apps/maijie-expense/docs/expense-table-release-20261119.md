# 费用明细布局与事项排序正式发布

2026-11-19 11:21:30（北京时间）根据用户“发布”授权完成上线。工作台入口：/maijie-expense/release-20261119-expense-table/。保存当前内容后关闭重开财务报销加载新版，统一预览继续保留。

- 移除“新增费用默认归入”，同一事项费用支持拖拽及上移／下移，保存后保留顺序。
- 申请和审批费用说明始终展开，取消展开／收起；说明列增加空间，日期、金额及费用类型保持紧凑。
- 部门／项目归属名称直接显示，审批取消查看下拉；事项分组和费用归属均衡分配宽度。
- 修复无事项时“创建事项”按钮与拖拽柄相加越界、覆盖费用归属的问题，优化日期输入留白，费用类型筛选默认显示“全部”。

使用已确认预览的隔离源码发布报销前端及工作台入口。后端和业务数据模型未变更，现有接口支持排序保存。

验证：显式使用 server.env.docker 经 scripts/frontend-release.py 构建和配置预检；192 个正式构建文件与最终已验证预览逐文件 SHA256 一致。68 项组件／表格／排序检查通过，沿用相同产物的 2048、1440、1024、390 申请与审批浏览器验证，包含空白费用按钮边界、创建分组、归属选择、说明、日期、附件、税额、保存失败及手机回归。实际 HTTP 缓存回归通过，新工作台路径可以加载新版。业务测试全部 mock。

上线检查：新／旧／根入口内容与缓存头正确，191 个公网资源及容器内产物哈希一致，旧资源继续可用；工作台实际模块路径已更新；匿名业务请求被拒绝，服务健康。其他容器及无关运行配置未变化。23 个应用清单静态检查通过（该项跳过 Secret），准备阶段另外验证了本应用 Secret 文件权限。

备份与回退：`backups/apps/maijie-expense/expense-table-release-20261119-031903`，落在 /dev/sda XFS 新盘。包含旧镜像、通过 pg_restore --list 检查的数据库备份、源码及运行配置。新镜像：`sha256:b08086a4088e55c6528a714f84f3a1e041e59091f5216834f191ed27873e2712`。回退使用该目录 `release.py --rollback`，保留后续版本冲突保护，不覆盖业务数据库。

证据：result.json、scope-validation.json、source-manifest.json、tested-build.json、build.log、component.log、unified-browser.log、cache.log、prepare.log、publish.log。交互截图位于最终预览 `backups/apps/maijie-expense/empty-row-layout-preview-20261119-031111/browser/`。
