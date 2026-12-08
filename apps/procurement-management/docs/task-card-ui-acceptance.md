# 采购任务管理大卡片布局验收

日期：2026-10-28。范围为采购任务首页四视图和五个二级工作区的桌面内容区（≥768px）。本次仅调整采购 App 前端布局、相关测试及文档，不部署，不修改其他 App、业务 API、数据库或授权规则。开始时已有的 BOM、筛选及账套等工作树修改继续保留。

后续调整：桌面全页面留白已统一为 7px，首页任务详情移入大卡片下方，仅与表格及结果栏分栏；上方标签和工具区保持通栏。当前实现和验证见[页边距与列表分栏验收](list-split-ui-acceptance.md)。下文保留首次大卡片改造的历史结果。

## 实现

- 四个首页视图的主标签和操作按钮放在大卡片头部，下方通过细分隔线衔接当前工作区。五个二级工作区复用相同结构，保留原有标题、说明、面包屑和操作，不新增四视图标签。
- 外框使用平台白底、1px 浅灰边框、8px 圆角，无装饰阴影。工作区内部保留原有统计、状态分类、工具栏、表格及结果栏的顺序和轻量边框；警告仍在所属卡片内。
- 任务详情位于大卡片之外。宽桌面继续并列显示并支持鼠标拖动、键盘调宽；≤1200px 继续上下排列，列表和详情保持各自可操作高度。
- 标签单行横向浏览，操作区按组换行。卡片正文可滚动，宽表保留内部横纵滚动、固定表头和表头筛选。进度视图的“全部视图”菜单改为相对表格面板定位，最大高度受面板限制，解决 1024px 和详情分屏时的菜单底部裁切。
- 新布局样式单独放在 `task-card.css`，限定采购任务工作台。手机端新增包装采用 `display: contents`，保留原来的控件顺序和列表／详情间距；没有按视口条件重新挂载组件。
- URL、视图偏好、业务组件及事件契约保持不变，继续使用原来的 busy、草稿离开保护、焦点及遮罩逻辑。

## 截图与内容对照

以本次开始时的完整工作树页面为基线，而非 Git HEAD。改造前后各保存 14 个页面／状态 × 3 种尺寸，共各 42 张截图：四视图、五个二级工作区、任务摘要、来源详情、内部需求表单、采购需求表单、接单待办。

- [改造前截图](evidence/task-card/before/)及[内容清单](evidence/task-card/before/inventory.json)
- [改造后截图](evidence/task-card/after/)及[内容清单](evidence/task-card/after/inventory.json)
- 示例：[1440px 流程节点](evidence/task-card/after/workflow-1440.png)、[1024px 采购计划](evidence/task-card/after/plan-1024.png)、[独立任务详情](evidence/task-card/after/task-detail-1440.png)、[采购需求来源池](evidence/task-card/after/demand-source-1440.png)、[390px 进度视图](evidence/task-card/after/progress-390.png)
- [18081 真实开发入口](evidence/task-card/live-18081.png)

截图使用隔离的原型对照数据和固定时间 `2026-10-26T04:00:00Z`，时区为 Asia/Shanghai，不向开发业务库写入样例数据。可见文字摘要、控件摘要、表头、行数前后一致；42 个状态均无页面横向溢出。390×844 下记录的页头、标签、表格、详情及表单关键几何尺寸前后误差不超过 0.5px。

当前基线在 1440×900 下的表格滚动区域可见高度如下。新卡片边框和正文留白合计占用额外 11px；表格仍可内部滚动，既有首屏高度下限检查通过。

| 视图 | 改造前 | 改造后 |
| --- | ---: | ---: |
| 进度视图 | 589px | 578px |
| 流程节点 | 628px | 617px |
| 采购计划 | 479px | 468px |
| 库存与备库 | 528px | 517px |

## 验证结果

- 前端单元测试：114/114 通过。
- 采购任务相关浏览器回归：一次串行执行 14/14 通过，覆盖九个工作区、直达／刷新／历史、视图和筛选配置、CSV、采购任务主链路、草稿／遮罩／键盘保护、详情并列和堆叠、调宽、菜单可点击及固定筛选行随列表滚动。测试集合为 `procurement.browser.test.mjs`、`task-ui-layout.browser.test.mjs`、`task-split.browser.test.mjs`、`workflow-scroll.browser.test.mjs`，不代表整个 App 的全量浏览器集合。
- 截图内容与手机几何对照：42/42 通过。
- 最终前端构建：通过。保留既有大包超过 500kB 的 Vite 提示，本次没有调整业务拆包。
- `18081` 真实开发入口：九个工作区的统一卡片、首页与二级页的标签边界、桌面／手机包装、真实登录与岗位、权限页、刷新、前进后退、三种尺寸及连续 31 秒无循环重载检查通过；无页面脚本错误。检查只读，不提交业务表单。
- `git diff --check -- apps/procurement-management`：通过。

日志：[单元测试](evidence/task-card/unit.log)、[浏览器回归](evidence/task-card/browser.log)、[截图对照](evidence/task-card/compare.log)、[构建](evidence/task-card/build.log)、[真实开发入口](evidence/task-card/live.log)。历史的紧凑化验收与截图保留在[原 UI 验收记录](task-ui-acceptance.md)。

## 复验

从仓库根目录执行：

```bash
npm --prefix apps/procurement-management/frontend test
npm --prefix apps/procurement-management/frontend run build
node --test --test-concurrency=1 apps/procurement-management/frontend/tests/procurement.browser.test.mjs apps/procurement-management/frontend/tests/task-ui-layout.browser.test.mjs apps/procurement-management/frontend/tests/task-split.browser.test.mjs apps/procurement-management/frontend/tests/workflow-scroll.browser.test.mjs
PROCUREMENT_UI_EVIDENCE_ROOT=apps/procurement-management/docs/evidence/task-card node apps/procurement-management/frontend/tests/task-ui-capture.mjs compare
npm --prefix apps/procurement-management/frontend run test:live
git diff --check -- apps/procurement-management
```

`task-ui-capture.mjs` 支持使用 `PROCUREMENT_UI_EVIDENCE_ROOT` 指定独立的 `before`、`after` 目录；未指定时仍使用原来的 `docs/evidence/task-ui/`。本次使用 `task-card/`，保留原历史截图。
