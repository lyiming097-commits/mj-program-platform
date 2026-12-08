# 任务节点编辑布局稳定

发布补充：本文最终两行排版、本体隐藏来源及长负责人编辑稳定修复已于北京时间 2026-11-23 17:59:23 随 `task-personal-ui-20261123-v1` 上线，见 [发布记录](personal-view-release-2026-11-23.md)。下文保留开发过程，不再作为待发布状态。

2026-11-23：仅更新统一前端预览，未正式部署；没有后台、数据库或生产业务数据修改。

后续深查已修复长负责人编辑时状态跳位，并完成本文所列目录、新建快捷键与日期文档的旧失败核查。日期菜单为测试模拟时钟倒退，已修正测试并通过六种文档场景；当前结果见 [深查记录](personal-view-audit-2026-11-23.md)，下方保留当时验证过程。

## 交互与范围

用户要求选中及编辑时，下面的信息和左侧完成勾选不跳动，同时增加任务卡片的基础宽度。

原先进入标题编辑会用另一套表单替换整张卡片，勾选消失且底部信息间距变化。现在任务保留原卡片，仅在标题位置覆盖原生输入框；原标题隐藏但继续占位。选中、进入编辑、输入长草稿、取消退出时，完成勾选、负责人、状态、周期、日期、倒计时和引用来源的位置与卡片尺寸保持。已有任务的长草稿在标题区域内滚动，保存成功后才按新内容自然排版；新建任务没有原标题尺寸，继续随输入自然增长。

编辑期间保留完成勾选的外观，禁止误触完成。原有输入法、原生撤销、Enter／Tab 保存回选中态、Esc 取消、@分配及导航草稿保护继续使用原处理流程。文本标签编辑不改。

普通任务的最小宽度由180px改为240px，初始宽度由220px同步改为240px，避免首次测量后二次扩宽；最大宽度仍为440px。纯文本标签、仅标题形态、任务池和列表的专用宽度不改变。上一轮状态气泡位于周期／日期行最左侧的预览调整保留。

## 验证

- 前端预览构建通过：`npm run build -- --outDir /tmp/task-inline-stable-preview-20261123`。此产物仅用于验证，不可直接替换生产。
- 布局及列表相关单测16项通过：`node --test src/treeLayout.test.js tests/task-view-board.test.mjs`。
- `deadline-inline.browser.test.mjs` 为短标题、长标题和引用任务检查卡片及各信息元素的几何位置，在选中、F2编辑、长草稿输入、Esc退出之间误差不超过1px；日期编辑与跨日倒计时原流程通过。
- 元信息显隐、导航草稿保护、原生撤销浏览器检查通过；截图已人工检查。
- 任务池普通与队列两种接收／重试流程通过；目录搜索和真实任务标题的@分配场景通过。
- 文档存储的company、memo、company-local、daily-local、memo-local流程通过。

补充运行的旧测试存在三处失败，不将其报告为全套通过，也未为通过旧测试改写业务规则：

1. 目录管理员用例缺少 `/api/task-management/settings/department-scope` 模拟接口，与本轮卡片布局无关。
2. 自定义视图快速新建用例第331行期待编辑态Enter保存后自动打开兄弟任务编辑器，与当前“先回到选中态”的规则不符；冻结发布源同位置复现。
3. daily非local文档流程出现右键菜单未打开／未保持：首次在第343行“新增任务”超时，单独重跑则通过新增、在第380行“删除本标签”超时。冻结发布源同样在第343行失败；浏览器日期固定为11月19日，无控制台或业务请求异常。属于本轮之前已存在的未定位问题，不能据此声称整个文档浏览器套件通过。

全部浏览器业务请求使用模拟接口，没有生产测试写入。

## 证据

- 显示与编辑截图：`/tmp/task-inline-deadline-02efZU/task-title-display-wider.png`、`/tmp/task-inline-deadline-02efZU/task-title-edit-stable.png`
- 日期与几何补查：`/tmp/task-inline-deadline-7mZNVG/`
- 元信息列表截图：`/tmp/task-metadata-visibility-JxBSpd/list-metadata-visibility.png`
- 任务池：`/tmp/task-pool-browser-bstN3c/`、`/tmp/task-pool-browser-FEE2Cf/`
- 文档通过证据：`/tmp/task-document-browser-JT8Noz/`、`/tmp/task-document-browser-WDTWS6/`、`/tmp/task-document-browser-2ISHa1/`、`/tmp/task-document-browser-IVdaIX/`、`/tmp/task-document-browser-0nCI2K/`
- daily当前源复跑：`/tmp/task-document-browser-fudWKC/`；冻结发布源复现：`/tmp/task-document-browser-i18Np3/`

后续正式发布需用户明确要求，并走标准前端配置预检、备份及上线验证。本轮不重复执行历史任务池接收初始化。

## 来源显示补充

用户随后指出本体卡片不需要底部来源（截图中的“产品部”）。共用 `taskNodeSourceLabel` 按当前节点的本体／引用身份隐藏本体来源，来源行随之移除、不保留空白。引用及任务池／提醒等汇总位置继续展示来源，仍沿用视图级来源开关、悬停路径和对侧定位；不会因为底层共享任务标有本体身份而隐藏引用的来源。

6项来源单测和元信息显隐浏览器流程通过：公司图本体不显示来源／空行，部门图引用保留来源且开关可用，列表本体也不显示来源，负责人编辑及日期排版保持。前端预览构建通过，产物 `/tmp/task-original-source-preview-20261123/`；截图 `/tmp/task-metadata-visibility-7ec2cK/list-metadata-visibility.png` 已人工检查。所有业务接口使用模拟数据，尚未正式部署。

来源导航完整浏览器流程也通过（`task-source-navigation.browser.test.mjs`，证据 `/tmp/task-personal-regression-I254d8/`）：引用、任务池、提醒和归档的来源跳转仍有效，对侧本体居中，日期／备忘录本体不重复显示来源，同视图双窗及最后离开状态保持。

## 信息两行排版

用户随后调整两行内容：第一行为“状态＋负责人”，第二行为“来源＋短期／长期＋日期＋倒计时”，整体靠右。来源不再单独占第三行，本体继续隐藏来源；公司／部门列表继续由列头表达阶段，不额外显示状态气泡。

负责人容器预留六个字加图标的编辑宽度，查看时文字和点击区域仍按实际文字靠右；选中和编辑不挤动左侧状态。宽度测量与显示使用相同的两行组合，来源过长时优先省略来源文字，保留完整日期与周期；悬停路径、来源跳转和显隐设置保留。任务池及交办提醒共用节点同步更新，部门登记操作仍留在自定义操作区，移除其重复来源。

前端预览构建通过（`/tmp/task-node-meta-rows-preview-20261123/`）。日期／编辑稳定和元信息显隐两项浏览器流程均通过，检查短长标题、本体／引用、负责人六字编辑区、长来源、跨年日期与倒计时；截图已人工核对：`/tmp/task-metadata-visibility-9Re22O/reference-two-row-metadata.png`、`/tmp/task-inline-deadline-p3XYYB/task-title-edit-stable.png`。首轮浏览器加载曾遇到 `ERR_NETWORK_CHANGED`，顺序重跑后通过。尚未正式部署。
