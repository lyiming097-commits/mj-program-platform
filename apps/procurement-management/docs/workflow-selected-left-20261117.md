# 流程列表选中蓝条移至最左侧

日期：2026-11-17。仅更新统一前端预览，尚未正式发布。

## 实现

原选中蓝条按订单详情入口定位，显示在“订单编号”单元格左侧，换列后也随订单列移动。桌面流程列表现按最左侧“公司账套”单元格定位蓝条，适用于“全部执行中”和各流程节点。

仅调整 `WorkflowWorkspace.vue` 的桌面选中样式，复用现有 `.pm-ledger-cell` 标记和账套合并单元格。多条明细沿合并单元格显示一条连续蓝条，续行中的产品等单元格不重复画蓝条；选中蓝底、分组和斑马纹计算保留。手机、共享表格、后端、API 和数据库均未修改。

## 验证

前端构建成功，仅用于开发验证，保留既有超过 500 kB 的分包提示，见 [build.log](evidence/workflow-selected-left-20261117/build.log)。现有隔离真实 API 浏览器套件 4 项全部通过，见 [browser-initial.log](evidence/workflow-selected-left-20261117/browser-initial.log)。

浏览器既有选中态断言同步到首列，在 1440×900、1024×768 检查订单列及合并续行没有多余蓝条，覆盖两个分组节点和截图中的“全部执行中”。同时回归选中蓝底、同订单多条明细、组头固定灰底、产品组斑马纹、键盘操作、会话折叠、分页、详情定位、导出、错误重试及 390×844 手机。首例包含隔离后端迁移初始化，增加两种桌面尺寸的选中操作后，将其超时上限从 120 秒调整为 150 秒，没有减少断言。

初轮截图包含详情加载过渡态，部分画面未滚动至选中行。原图保留在 `evidence/workflow-selected-left-20261117/initial-screenshots/`；截图步骤已增加等待真实详情关闭按钮和定位选中账套单元格。该场景定向复测通过（1 项通过、3 项按名称过滤跳过），见 [browser-screenshots.log](evidence/workflow-selected-left-20261117/browser-screenshots.log)。没有再次修改业务代码或放宽样式断言。

已人工核对以下六张选中态截图，蓝条均位于公司账套列最左侧，合并明细连续显示。

| 页面 | 1440×900 | 1024×768 |
| --- | --- | --- |
| 全部执行中 | [桌面](evidence/workflow-selected-left-20261117/workflow-selected-all-1440.png) | [较窄桌面](evidence/workflow-selected-left-20261117/workflow-selected-all-1024.png) |
| 待接收 | [桌面](evidence/workflow-selected-left-20261117/workflow-selected-pending-1440.png) | [较窄桌面](evidence/workflow-selected-left-20261117/workflow-selected-pending-1024.png) |
| 备料中 | [桌面](evidence/workflow-selected-left-20261117/workflow-selected-purchase-1440.png) | [较窄桌面](evidence/workflow-selected-left-20261117/workflow-selected-purchase-1024.png) |

运行中的统一预览已读取首列蓝条样式，模块及样式均为 HTTP 200，健康检查正常，见 [preview.json](evidence/workflow-selected-left-20261117/preview.json)。

## 交付状态

已更新[统一前端预览](https://oa.hzmaijie.com:4433/__preview/start?app=procurement-management)，继续连接生产 API，保留原登录、权限及审计。真实业务回归使用隔离后端，未在生产创建测试数据。

实现及本轮验证已完成，无新增技术债务、临时妥协或已知业务风险。待办 P1 为预览确认后的统一正式发布，既有债务及无关工作树修改保留。
