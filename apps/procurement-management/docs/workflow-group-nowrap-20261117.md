# 流程分组资料与统计单行显示

桌面“待接收”“备料中”的负责人统计、产品编码／型号／品牌／单位资料及产品统计分别保持单行，空间不足时显示省略号。资料与统计仍按原有分组布局排列；产品名称保留原有换行行为。

`WorkflowWorkspace.vue` 为两类资料复用原文生成函数，展示文字与 `title` 提示使用同一内容。完整文字保留在 DOM 中，不截断业务值；悬停可查看完整内容，屏幕阅读器仍可读取完整按钮名称。样式只作用于桌面分组资料，不改共享表格、手机或其他流程节点。

保留分组固定灰底、按产品组重算明细斑马纹、最左侧选中蓝条、分组吸附、横向滚动、会话折叠状态和分栏宽度操作。无需后端、接口或数据库变更。

## 验证

在既有真实 API 隔离浏览器回归中增加文本实际行数、纵向溢出、省略样式、完整提示及窄分栏确实发生省略的断言；沿用横向最左／中间／最右、键盘折叠、鼠标及键盘调宽的几何检查。检查 1440×900、1024×768，并回归 390×844 手机及其他节点。

最终定向浏览器回归 **2 项通过、0 失败，3 项无关场景按名称跳过**，见[浏览器日志](evidence/workflow-group-nowrap-20261117/browser.log)。前端 `npm run build` 通过（31.93 秒），保留既有大于 500kB 分包提示，见[构建日志](evidence/workflow-group-nowrap-20261117/build.log)。无后端变化，无需新增迁移或重复执行 Django 检查。

| 场景 | 1440×900 | 1024×768 |
| --- | --- | --- |
| 待接收，横向最右 | [截图](evidence/workflow-group-nowrap-20261117/workflow-split-pending-1440.png) | [截图](evidence/workflow-group-nowrap-20261117/workflow-split-pending-1024.png) |
| 备料中，横向最右 | [截图](evidence/workflow-group-nowrap-20261117/workflow-split-purchase-1440.png) | [截图](evidence/workflow-group-nowrap-20261117/workflow-split-purchase-1024.png) |

390×844 手机回归：[待接收](evidence/workflow-group-nowrap-20261117/workflow-colors-mobile-pending.png)、[备料中](evidence/workflow-group-nowrap-20261117/workflow-colors-mobile-purchase.png)。

初次测试把 `Range.getClientRects()` 返回的矩形个数当成行数，Chromium 对省略文字返回两个同一纵向位置的矩形，独立诊断见[矩形数据](evidence/workflow-group-nowrap-20261117/range-diagnostic.json)；已按实际纵向位置统计。另一处测试误要求拖宽后的短统计也必须发生省略，改为仅在初始窄分栏断言实际省略，其余宽度仍验证单行及完整原文。两次测试假设修正均未修改页面代码，原始记录保留在 `browser-initial.log`、`browser-width-check.log`，最终以全部定向场景通过为准。

可重复运行命令（在 `frontend/`）：

```bash
CHROMIUM_PATH=/home/h3c/.cache/ms-playwright/chromium-1228/chrome-linux64/chrome \
PROCUREMENT_TEST_PYTHON=/usr/local/mj_program_platform/.local/venvs/procurement-management/bin/python \
node --test --test-concurrency=1 --test-name-pattern='分栏横向滚动|两节点分组固定灰底' tests/workflow-groups.integration.test.mjs
npm run build
```

证据目录：[`evidence/workflow-group-nowrap-20261117/`](evidence/workflow-group-nowrap-20261117/)。浏览器使用临时数据库、媒体目录、Auth 测试目录与独立上下文，不写生产业务。

## 交付边界

代码已供[统一前端预览](https://oa.hzmaijie.com:4433/__preview/start?app=procurement-management)按需加载，预览继续连接现有生产 API，未正式部署。统一预览服务健康，采购预览按有权限用户首次访问启动；匿名入口保持 401 身份校验，见[预览检查](evidence/workflow-group-nowrap-20261117/preview.json)。本次未绕过预览登录校验，实际界面通过隔离前端与真实 API 验证。

- 已实现：指定分组资料及统计单行省略、完整内容提示及相关浏览器回归。
- 未完成：统一预览确认后的正式发布与上线验证，优先级 P1。
- 新增技术债务及临时妥协：无。
- 风险与建议：窄分栏会省略部分资料，原文可悬停查看；既有构建分包体积提示及其他债务保持原状态。后续修改分组布局时继续运行本次几何及文本行数回归。
