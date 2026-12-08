# 待接收和备料中列位置互换

日期：2026-11-17。范围为桌面“待接收”“备料中”，仅更新统一前端预览，尚未正式发布。

## 实现

`WorkflowWorkspace.vue` 在现有桌面列定义生成后，仅对这两个节点交换“订单编号”和“产品名称”的完整列对象。当前起始列顺序为：公司账套、产品名称、客户、需求类型、办理类型、产品编码、订单编号、订单数量。

列宽、表头筛选及业务单元格按原字段键随列移动，订单编号保留原详情入口、合并规则及选中蓝条。导出沿用当前列顺序。现有产品分组、组内斑马纹计算及统计继续使用原业务键；手机和其他节点沿用原列序。没有修改共享组件、后端、API 或数据库。

## 验证

前端构建已通过，仅用于开发验证，保留既有超过 500 kB 的分包提示，见 [build.log](evidence/workflow-column-swap-20261117/build.log)。统一预览健康，运行中的模块已提供限定两节点的列交换逻辑，见 [preview.json](evidence/workflow-column-swap-20261117/preview.json)。

现有隔离真实 API 浏览器套件 4 项全部通过，见 [browser.log](evidence/workflow-column-swap-20261117/browser.log)。覆盖两个节点在 1440×900、1024×768 的分组、斑马纹、订单详情入口、合并单元格、选中蓝条、键盘操作、分页、导出、错误重试及手机回归；使用临时数据库及媒体目录，没有写入生产业务数据。本次没有新增测试或更改既有测试断言。

已人工核对两节点、两种桌面尺寸及 390×844 手机截图，产品名称已位于桌面第二列，订单编号已移动至原产品名称位置，列头、筛选控件与数据内容对应。手机保留订单编号在前的原列序。

| 节点 | 1440×900 | 1024×768 | 390×844 手机 |
| --- | --- | --- | --- |
| 待接收 | [桌面](evidence/workflow-column-swap-20261117/workflow-colors-pending-1440.png) | [较窄桌面](evidence/workflow-column-swap-20261117/workflow-colors-pending-1024.png) | [手机](evidence/workflow-column-swap-20261117/workflow-colors-mobile-pending.png) |
| 备料中 | [桌面](evidence/workflow-column-swap-20261117/workflow-colors-purchase-1440.png) | [较窄桌面](evidence/workflow-column-swap-20261117/workflow-colors-purchase-1024.png) | [手机](evidence/workflow-column-swap-20261117/workflow-colors-mobile-purchase.png) |

## 交付状态

已更新[统一前端预览](https://oa.hzmaijie.com:4433/__preview/start?app=procurement-management)，继续连接生产 API 并保留原登录、权限与审计。

实现及本轮验证已完成，无新增技术债务、临时妥协或已知业务风险。待办 P1 为预览确认后的统一正式发布。既有债务及无关工作树修改保留。
