# 流程节点斑马纹按产品组重新计算

日期：2026-11-17。仅更新统一前端预览，尚未正式发布；本记录更新[初版配色](workflow-group-colors-20261117.md)中的整页连续计算规则。

## 当前规则与实现

桌面“待接收”“备料中”每个二级产品组独立从白色 `#ffffff` 开始，组内按订单交替使用白色与极浅蓝色 `#f8fbff`。同产品组内，同订单的多条源明细保持同色；进入下一个产品组重新从白色计算，负责人不同的产品组也各自独立。只有一笔订单的产品组全部为白色。

`WorkflowWorkspace.vue` 复用已有订单组及稳定 `productGroupKey`，分别累计各产品组的订单序号。计算基于完整列表数据，展开折叠不参与计数。订单单元格合并、分页和业务明细保持现有规则。手机及其他节点沿用原计算方式；负责人和产品标题继续固定灰底 `#f1f5f9`，任务选中蓝底 `#eff6ff`、订单左侧蓝条及键盘焦点继续生效。

## 本轮验证

| 检查 | 结果与证据 |
| --- | --- |
| 相关单元测试 | 分组、接单及交期相关 9 项全部通过：[unit.log](evidence/workflow-group-stripes-20261117/unit.log) |
| 隔离真实 API 浏览器回归 | `workflow-groups.integration.test.mjs` 4 项全部通过：[browser.log](evidence/workflow-group-stripes-20261117/browser.log) |
| 前端构建 | `npm run build` 成功，仅用于开发验证；保留既有超过 500 kB 的分包提示：[build.log](evidence/workflow-group-stripes-20261117/build.log) |
| 统一预览 | 健康检查正常，运行中模块包含按产品组计数逻辑，模块和样式均为 HTTP 200；匿名入口仍为 401：[preview.json](evidence/workflow-group-stripes-20261117/preview.json) |

浏览器直接读取每个明细单元格的实际背景颜色，在 1440×900、1024×768 的两个节点逐组验证。待接收 25 个产品组和备料中 2 个产品组的首订单均为 `rgb(255,255,255)`；待接收首产品组含两笔订单和三条源明细，第二笔订单的两条明细均为 `rgb(248,251,255)`。备料中两个组各只有一笔订单，所以均为白色，符合独立起算规则。

同时验证组头固定灰底、悬停、Enter／空格折叠与展开、剩余行及重新展开后的配色稳定、任务选中及蓝条、Tab 键盘焦点。既有回归覆盖本人默认展开、他人默认折叠、会话保留、完整产品组分页、详情定位、完整导出、加载失败重试、旧后端提示和 390×844 手机接口／布局；其他节点未启用两级分组专用模式。

验收使用隔离 Django API、临时数据库及媒体目录和固定 Auth 目录，未写生产业务数据。浏览器套件总耗时约 132 秒，首例约 118 秒包含隔离后端迁移初始化。

| 节点 | 1440×900 | 1024×768 | 390×844 手机 |
| --- | --- | --- | --- |
| 待接收 | [桌面](evidence/workflow-group-stripes-20261117/workflow-colors-pending-1440.png) | [较窄桌面](evidence/workflow-group-stripes-20261117/workflow-colors-pending-1024.png) | [手机](evidence/workflow-group-stripes-20261117/workflow-colors-mobile-pending.png) |
| 备料中 | [桌面](evidence/workflow-group-stripes-20261117/workflow-colors-purchase-1440.png) | [较窄桌面](evidence/workflow-group-stripes-20261117/workflow-colors-purchase-1024.png) | [手机](evidence/workflow-group-stripes-20261117/workflow-colors-mobile-purchase.png) |

## 交付状态与后续

已进入[统一前端预览](https://oa.hzmaijie.com:4433/__preview/start?app=procurement-management)，继续连接生产 API 并保留原登录、权限和审计。本轮没有修改后端、API 或数据库，未正式部署。

实现与本轮验证已完成，无新增技术债务、临时妥协或已知业务风险。待办 P1 为用户预览确认后的统一正式发布；既有构建体积提示及其他债务状态保留。工作树中的无关修改保持原样。
