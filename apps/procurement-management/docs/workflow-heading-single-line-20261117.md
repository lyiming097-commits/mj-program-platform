# 分栏连续拖动时分组整行换行修复

用户反馈上次单行修复后，左右拖动仍会换行。原因是上次只给资料及统计各自设置了 `white-space: nowrap`，外层分组按钮仍为 `flex-wrap: wrap`，产品名也允许断行。每段文字本身只有一行，但整个资料区、统计区仍会在分栏变窄时移到下一行，分组行高随拖动变化。

`WorkflowWorkspace.vue` 改为整条分组标题共用一个单行内容容器，名称、资料及统计均以行内内容排列，外层禁止 flex 换行。折叠图标独立保留，文字容器允许收缩并统一显示省略号。完整名称、编码、型号、品牌、单位和统计保留在文本及同源 `title` 中，包含“本人”标记；不截断业务数据。

仅桌面“待接收”“备料中”采用此规则，分组名称也随整行统一省略。保留负责人／产品两级分组、分栏布局、滚动吸附、固定灰底、折叠、最左侧选中条及明细斑马纹。手机及其他节点保持原布局，无后端、接口或数据库变更。

## 验证

原回归只检查每段资料各自的行数，未检查这些段是否处于同一行。现在直接检查整个分组标题的真实文字行数、整行省略与完整提示，以及分组行高。

两节点在 1440×900 下保持鼠标按下，按多个位置连续向左／右拖动，包括最窄分栏与反向拉宽，每个位置均检查两级分组始终一行、行高不变。继续检查横向最左／中间／最右、键盘调宽、键盘折叠、详情关闭，以及 1024×768 原有上下分栏。回归手机、其他节点、分组默认折叠、分页、会话状态、定位、错误重试及导出。

浏览器回归 **5 项通过、0 失败、0 跳过**，含隔离数据库完整迁移共 148.32 秒，见[完整日志](evidence/workflow-heading-single-line-20261117/browser.log)。连续拖动实测列表宽度约 228～710px，两级标题均为一行，行高始终 40px。前端 `npm run build` 通过（19.07 秒），保留既有大于 500kB 分包提示，见[构建日志](evidence/workflow-heading-single-line-20261117/build.log)。无后端变更，无需新增迁移或重复 Django 检查。

| 场景 | 1440×900 | 1024×768 |
| --- | --- | --- |
| 待接收，横向最右 | [截图](evidence/workflow-heading-single-line-20261117/workflow-split-pending-1440.png) | [截图](evidence/workflow-heading-single-line-20261117/workflow-split-pending-1024.png) |
| 备料中，横向最右 | [截图](evidence/workflow-heading-single-line-20261117/workflow-split-purchase-1440.png) | [截图](evidence/workflow-heading-single-line-20261117/workflow-split-purchase-1024.png) |
| 持续拖到最窄分栏 | [待接收](evidence/workflow-heading-single-line-20261117/workflow-split-narrow-pending-1440.png)／[备料中](evidence/workflow-heading-single-line-20261117/workflow-split-narrow-purchase-1440.png) | 沿用原上下分栏 |

手机 390×844 回归：[待接收](evidence/workflow-heading-single-line-20261117/workflow-colors-mobile-pending.png)、[备料中](evidence/workflow-heading-single-line-20261117/workflow-colors-mobile-purchase.png)。真实接口测试使用隔离数据库、Auth 目录、媒体和浏览器上下文，不写生产业务。

复跑命令（在 `frontend/`）：

```bash
CHROMIUM_PATH=/home/h3c/.cache/ms-playwright/chromium-1228/chrome-linux64/chrome \
PROCUREMENT_TEST_PYTHON=/usr/local/mj_program_platform/.local/venvs/procurement-management/bin/python \
node --test --test-concurrency=1 tests/workflow-groups.integration.test.mjs
npm run build
```

## 交付与后续

仅更新[统一前端预览](https://oa.hzmaijie.com:4433/__preview/start?app=procurement-management)，连接现有正式 API。已核验实际预览 Vite 模块和 scoped 样式均返回 200，包含整行内容容器及外层不换行规则，见[预览检查](evidence/workflow-heading-single-line-20261117/preview.json)。未正式部署。

- 已实现：整条分组标题禁止换行、统一省略及完整提示，补齐连续左右拖动时的实际行数／行高检查。
- 未完成：预览确认后的统一正式发布与上线核验，优先级 P1。
- 新增技术债务及临时妥协：无。
- 风险与建议：窄分栏优先显示名称，后续资料可能被省略，可悬停查看整条完整内容；后续调整分组结构或分栏样式时保留本次连续拖动回归。其他工作树修改及既有技术债务保留。
