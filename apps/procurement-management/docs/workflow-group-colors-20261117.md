# 流程节点分组固定配色

日期：2026-11-17。本次仅更新统一前端预览，尚未正式发布。

本记录保留初版固定配色的实现及验收过程。后续已按用户最新要求改为每个二级产品组独立重算斑马纹，最新规则、复测及截图见[按产品组重算](workflow-group-stripes-20261117.md)；下文的整页连续序列属于初版规则。

## 实现

桌面“待接收”“备料中”的负责人和产品标题固定使用现有 `--mj-workspace` 灰底（`#f1f5f9`），不再受表格行位置、展开折叠和悬停影响。明细仍按同一产品组内的订单连续交替使用白色 `#ffffff` 与极浅蓝色 `#f8fbff`；同订单的多条源明细同色，隐藏分组仍计入原序列。任务选中继续使用 `#eff6ff` 蓝底，订单单元格保留蓝条。

在 `WorkflowWorkspace.vue` 的桌面两级分组模式添加作用范围标记，并用局部选择器固定标题背景；复用现有 `DataTable`、分组状态及颜色变量。共享表格默认样式、手机和其他节点保持原有行为，没有修改业务后端、API、分页、权限或数据库。

浏览器初轮发现应用全局 `focus.css` 使用 `outline: none !important`，会覆盖原有分组及明细的键盘焦点边框。按本次已确认要求，仅在这两个桌面节点为标题按钮及可操作明细行恢复蓝色 2px 焦点边框，局部优先级用于覆盖全局重置，未改变其他页面的焦点政策。初轮失败日志保留在 [browser-initial.log](evidence/workflow-group-colors-20261117/browser-initial.log)。

验收夹具补充同一订单、同一产品的两条独立源明细，原分页及导出断言同步实际行数。夹具仅用于自动清理的隔离数据库，不创建生产测试数据。

## 验证

| 检查 | 结果与证据 |
| --- | --- |
| 分组、流程及交期单元测试 | `workflow-groups.test.js`、`workflow-intake.test.js`、`workflow-delivery.test.js` 共 9 项全部通过，见 [unit.log](evidence/workflow-group-colors-20261117/unit.log) |
| 最终前端构建 | `npm run build` 成功，保留既有超过 500 kB 的分包提示，见 [build-final.log](evidence/workflow-group-colors-20261117/build-final.log) |
| 最终真实 API 浏览器套件 | `workflow-groups.integration.test.mjs` 4 项全部通过，见 [browser-final.log](evidence/workflow-group-colors-20261117/browser-final.log)；初轮发现的焦点覆盖已修复，初轮日志独立保留 |
| 实际计算颜色 | 两节点在 1440×900、1024×768 的组头均为 `rgb(241,245,249)`；明细为 `rgb(255,255,255)`／`rgb(248,251,255)`；选中行均为 `rgb(239,246,255)`，日志含四组 `WORKFLOW_COLORS` 实测结果 |

颜色验收覆盖负责人及产品标题的奇偶位置、悬停、Enter／空格展开折叠、剩余明细颜色稳定、同订单同产品多条源明细同色、跨负责人连续交替、任务全部相关行选中及订单蓝条。使用实际 Tab 导航检查标题及明细行的 2px 蓝色键盘焦点。既有三个场景继续覆盖本人默认展开、他人默认折叠、会话保留、产品组完整分页、详情定位、完整导出、加载与重试、旧后端提示及手机接口。

其他节点检查“全部执行中”不启用新增作用范围，手机 390×844 下两个节点也不启用；手机继续使用原接口和布局，无页面横向溢出。验收使用回环 Django API、完整迁移的临时 SQLite 数据库及媒体目录、固定 Auth 目录和隔离浏览器上下文，结束后自动清理，未写生产业务数据。

已人工核对截图：

| 节点 | 1440×900 | 1024×768 | 390×844 手机 |
| --- | --- | --- | --- |
| 待接收 | [桌面](evidence/workflow-group-colors-20261117/workflow-colors-pending-1440.png) | [较窄桌面](evidence/workflow-group-colors-20261117/workflow-colors-pending-1024.png) | [手机](evidence/workflow-group-colors-20261117/workflow-colors-mobile-pending.png) |
| 备料中 | [桌面](evidence/workflow-group-colors-20261117/workflow-colors-purchase-1440.png) | [较窄桌面](evidence/workflow-group-colors-20261117/workflow-colors-purchase-1024.png) | [手机](evidence/workflow-group-colors-20261117/workflow-colors-mobile-purchase.png) |

## 预览与交付

[统一前端预览](https://oa.hzmaijie.com:4433/__preview/start?app=procurement-management)继续连接生产 API，保留原登录、岗位权限和审计。运行中的采购 Vite 已读取本次作用范围、固定标题背景及局部键盘焦点样式；模块和样式均为 HTTP 200，预览健康，公网匿名入口仍为 401，见 [preview.json](evidence/workflow-group-colors-20261117/preview.json)。

本次无新增技术债务、临时妥协或已知业务风险。待办 P1 为预览确认后的统一正式发布；现有构建体积提示及其他技术债务状态保留。所有无关工作树修改保持原样。
