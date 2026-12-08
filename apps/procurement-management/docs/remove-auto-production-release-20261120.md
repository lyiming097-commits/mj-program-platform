# 移除自动下发生产任务单

2026-11-20，源码及统一前端预览已更新，**未正式发布**。本轮不修改生产数据、不停止或替换线上服务。线上后端和生产对接 worker 仍运行旧镜像，须配套发布后自动下发才会停止。

## 当前行为

- 删除生产下达配置按钮、表单、工艺确认交互及专用组件；删除配置读取／确认接口、输入校验和服务分支。
- 删除自动评估、物料覆盖拆批、新批次创建及新执行代理创建代码。后台只同步已登记的生产需求草稿，草稿不生成可执行车间任务。
- 未发送的历史 `batches` 投递从 worker 队列中排除，直接调用投递方法也不会发送；已发送回执可正常重放。其他材料、进度和撤销投递不变。
- 保留手工编制、保存、导出和下达生产任务单，保留原权限、版本、数量及实领校验。没有实际批次／执行的旧 scheduling 草稿在账套、任务和生产单锁内恢复为人工可办草稿；实际执行中的单据不改。
- 装配办理按实际存在的未撤销批次判断外部执行归属，只有旧 blocked 意图不会再阻拦人工编制；真实批次继续保留原数量占用。

## 保留能力与历史兼容

`ProductionReleaseIntent` 继续存储登记后的草稿同步引用；原 config、批次、投递及审计表不删除，不新增迁移。旧请求的 `productionRelease` 仅作兼容接收，不验证、不保存为自动配置、不触发下发；原幂等签名算法和已保存命令结果不改。

历史批次的进度、领料身份、仓储事实、申请撤销、恢复执行及最终释放额度继续使用原服务。新增只读 `GET /tasks/{id}/production-release-batches`，按现有任务可见范围返回历史；前端仅在确有批次时展示，取消／恢复继续使用原接口。历史原因草稿经过未保存保护；结果未明时冻结原请求并按同一操作 ID 核对。

原 `planner` 模块仅保留草稿需求和历史覆盖／冻结来源校验；运行时代码不再有批次及执行代理工厂。历史测试使用隔离夹具直接建立已下达快照，不运行退役的自动规划器。旧跨 App 自动下发 E2E 的采购 `activate` 夹具返回 410，不再将旧自动链作为当前验收路径；历史任务展示、进度、材料和撤销测试保留。

## 统一预览与发布边界

[统一预览](https://oa.hzmaijie.com:4433/__preview/start?app=procurement-management)连接当前生产 API。新后端声明 `features.manualProductionIssueOnly`；预览连接仍声明自动下发能力的旧后端时，可能触发自动链的自制产品零部件／车间登记禁用并说明需要配套后端，避免隐藏配置后仍触发旧逻辑。普通读取和历史查看保持原权限。权限版本保持 3。

预览采购服务正常，当前源码组件编译返回 200；统一预览健康信息包含采购 App，未登录启动请求返回 401，未绕过登录。完整新后端通过隔离 PostgreSQL 验证。

用户确认预览后，再将采购全部待发布更改统一冻结，配套发布前端、后端及生产对接 worker；其他 worker 按最终冻结版本统一核验。发布前按根流程备份数据库、源码、配置、权限和运行镜像，核对新盘挂载并完成健康与业务检查。本轮没有执行这些正式切换。

## 验证

- 隔离 PostgreSQL 完整迁移后，生产桥、手工模式、任务单、分组下达、装配、装配需求、零部件及生产登记共 **83/83** 项通过；删除运行时代理工厂后核心 **23/23** 项复验通过。
- 覆盖旧 pending／blocked／active／confirmed 状态不再自动创建批次或执行任务、草稿失败重试／幂等、登记事务回滚、冻结 BOM、停发旧批次、其他投递重试、手工生产下达、空意图不阻拦装配、真实批次仍阻拦重复办理、历史授权／进度／仓储／撤销。
- Django 系统检查通过；`makemigrations --check --dry-run` 为 `No changes detected`。
- 前端单元 **389/389**；最终禁用原因扫描通过。本次浏览器 **6/6**：1440、1024、768px 无自动配置入口、登记请求不携带自动配置、旧后端保护、历史撤销／恢复、同请求重试、提交中保护及未保存关闭保护。模拟写入均由隔离 API/mock 接收。
- 手工任务单扩展浏览器 **18/24**。其余 6 项全部在修改前源码隔离副本复现：控件高度断言 1 项，旧夹具缺少产品分工能力导致手工下达／入库补推禁用 3 项，旧关联合同列表定位 2 项。原始失败保留，不计为通过，按既有 PM-TEST-003 维护，不修改业务保护迎合夹具。
- 显式 `server.env.docker` 的隔离生产配置构建通过。保留既有大分块提示；未复制 Secret 到前端，未使用产物替换正式容器。

证据：[验证汇总](evidence/remove-auto-production-validation-20261120.json)、[核心后端](evidence/remove-auto-production-backend-20261120.log)、[专项浏览器](evidence/remove-auto-production-browser-20261120.log)、[前端单元](evidence/remove-auto-production-unit-20261120.log)、[构建](evidence/remove-auto-production-build-20261120.log)、[扩展回归](evidence/remove-auto-production-manual-browser-20261120.log)、[布局基线复现](evidence/remove-auto-production-baseline-layout-20261120.log)、[行为基线复现](evidence/remove-auto-production-baseline-behavior-20261120.log)、[源码指纹](evidence/remove-auto-production-source-20261120.json)。

## 备份、剩余工作与技术债务

改动前源码保存于 `backups/apps/procurement-management/remove-auto-production-release-20261120-1795139010987/`。`before-app` 为排除 Secret、依赖、缓存及业务文件的 App 源码快照；最初两处 preparation／worker 修改前的原版另存于该目录下的 `apps/procurement-management/...` 对应路径。此目录实际位于新盘 `/data/disk1/backups/mj_program_platform`；已核对 `/dev/sda`、XFS、UUID `b6a8a116-d267-4755-b300-758729d7750b`。

无新增业务实现技术债务，无权限或数据完整性临时妥协。保留历史协议和存储属于必要兼容范围，不清空或重建真实业务。P1 剩余为预览确认、配套正式发布及线上验证；P2 为既有浏览器夹具维护。正式切换前不能将本次源码完成表述为线上自动下发已经停止。
