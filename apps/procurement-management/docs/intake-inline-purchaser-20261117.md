# 采购分工负责人直接下拉选择

2026-11-17：桌面接单审批的“采购分工”已改为在负责人姓名位置直接选择人员，删除原“调整”表头、按钮列及桌面展开编辑行。复用 `PlatformSearchSelect`，支持点击及输入搜索；保留匹配状态、必填提示、原产品系列分组和赋值逻辑。资料缺失时仍显示原因并禁用选择，不能绕过原审批校验。只读记录继续显示姓名，手机保留原“调整”展开交互。

本次仅修改 `IntakeAssignments.vue` 及桌面 `intake-review.css`，更新受影响浏览器用例；没有修改后端、接口、数据库、权限或前一轮接收时逐产品调整负责人的规则。复用平台搜索控件是为了沿用现有人员搜索、键盘操作及浮层定位。

## 验证

- 相关接单、任务责任和流程单元测试 13 项通过，前端生产构建通过；保留既有大资源包提示。
- 现有隔离真实 API 布局验收两项通过，覆盖 1440、1024、768 桌面及 390 手机、只读审批记录、长内容滚动、姓名处选择、菜单不裁切、缺资料禁用、版本冲突留稿及固定错误带。
- 浏览器使用独立 PostgreSQL/API，不写生产数据。两个用例分别运行，运行间清空的仅为本任务隔离库；第二例清空后需重新补入迁移原有的全局设置初始记录，初次夹具缺失日志保留，补齐后定向复测。

日志及源码基线在仓库根目录 `backups/apps/procurement-management/inline-intake-purchaser-20261117-032738/`，实际位于指定新盘。写入前核实 `/dev/sda`、XFS 和 UUID `b6a8a116-d267-4755-b300-758729d7750b`。构建日志为 `frontend-build.log`；浏览器日志为 `browser-short.log` 和 `browser-long-final.log`。

截图见[1440 桌面](evidence/intake-layout/approval-1440.png)、[1024 桌面](evidence/intake-layout/approval-1024.png)、[手机](evidence/intake-layout/approval-390.png)和[负责人选择](evidence/intake-layout/assignment-picker-1440.png)。

## 交付边界

工作区源码已更新，[统一预览](https://oa.hzmaijie.com:4433/__preview/start?app=procurement-management)沿用登录与生产 API，应用按首次访问启动；预览服务已确认活跃，未登录访问仍被拦截。本次未正式部署；用户确认后，按根 `AGENTS.md` 统一发布采购应用全部待发布改动，届时重新核实新盘并完成配套备份、迁移及上线核验。

本次无新增技术债务、临时妥协或已知业务风险。剩余 P1 为预览确认及统一发布；保留此前负责人调整版本“有真实写入后优先前滚修复”的回退要求。
