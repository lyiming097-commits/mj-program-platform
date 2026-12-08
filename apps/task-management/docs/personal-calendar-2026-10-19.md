# 个人工作滚动日历

当前周黄色进一步调淡为 `#fffbeb`，替代下面上一版的 `#fef3c7`；只改局部颜色变量，今天深蓝底及其余状态保留。已部署，回执 `.local/task-calendar-pale-week-deploy-TC1hRA/deployed.json`，资源 `index-CaKnPh9B.js` / `index-BCiKRSRH.css`。发布样式颜色核对、实际发布资源的完整日历浏览器场景通过，已查看截图 `/tmp/task-day-picker-mDeCC2/panel.png`。开发服务器场景首屏曾空白，改用实际发布资源完整复验通过。构建、前端 healthy、入口、后端健康及迁移检查通过，后端、日期 worker、数据库未重启；测试未写线上业务数据。

当前周底色调整：周次格及该周日期格采用淡黄色 `#fef3c7`，优先于本月淡蓝底，跨月日期与悬停时同样保持该周底色。今天仍为深蓝底白字，单日选择、月份高亮、边框与滚动行为保留。沿用现有日历状态与平台变量，新增日历局部底色变量；完整日历浏览器场景通过，已核对截图 `/tmp/task-day-picker-4BLYLt/panel.png`。

当前周淡黄底已部署：回执 `.local/task-calendar-yellow-week-deploy-DxIx7o/deployed.json`，资源 `index-BeegoVSt.js` / `index-CIUTEE_F.css`。构建、前端 healthy、入口及后端健康接口、迁移检查通过，实际发布 CSS 已核对当前周覆盖与今天深蓝色规则。后端、日期 worker、数据库未重启；浏览器验证使用 mock API，未改线上业务数据。

最新样式：移除左侧月份竖列及其分段计算，日历恢复 392px 宽；顶部年月所对应的日期格（原黑色数字）统一使用平台淡蓝底 `#eff6ff`。相邻月份保留灰字，今天保留深蓝底白字，单日选择保留蓝色边框。年份／月份气泡、六行日期、周次、滚动与任务日期规则沿用原逻辑。14 项日期与布局单元测试、完整日历浏览器场景通过；已核对截图 `/tmp/task-day-picker-F5fgbk/panel.png`。

本月底衬版本已部署：回执 `.local/task-calendar-month-highlight-deploy-2zshCD/deployed.json`，发布资源 `index-N5R3iPBQ.js` / `index-D194vzgH.css`。实际发布资源上的完整日历浏览器场景复验通过，截图 `/tmp/task-day-picker-VEBOan/panel.png`；核对月份底衬、今天、周次、年月气泡与宽度，原滚动、日期选择、键盘、备忘录、任务操作和画布定位正常。前端 healthy，入口、后端健康接口及迁移检查通过；后端、日期 worker、数据库未重启。浏览器使用 mock API，未写线上业务数据。

月份侧栏已部署：周次左侧新增 40px 月份列，卡片宽度由 392px 增至 432px，日期格宽度和六行高度保留。同月的连续日期合成一段，月份文字居中；每一天占一周行高的 1/7，因此跨月周按两个月实际天数分段。按完整年月分组，支持跨年、闰月及仅一日的边缘月份；边缘文字向可见区域内避让，分段比例不放大。月份列和日期共用同一个滚动条带。15 项相关日期／布局单元测试通过，开发及发布资源的完整日历浏览器场景通过；验证 3/7 分界、月份高度和文字居中、仅一天的边缘显示，以及原滚动、选择、年月、键盘、备忘录和画布定位。截图 `/tmp/task-day-picker-mtOqar/panel.png`、`/tmp/task-day-picker-mtOqar/entry-2026-09-15.png`。回执 `.local/task-calendar-month-column-deploy-8FVEFL/deployed.json`，资源 `index-BWWHhR48.js` / `index-jErkVAQh.css`。前端 healthy，入口、后端健康及迁移检查通过，后端、日期 worker、数据库未重启；浏览器使用 mock API，未改线上业务数据。

年月气泡样式已部署：年份、月份分别使用浅灰底、灰边圆角气泡，悬停或选择面板打开时变为浅蓝底、蓝色文字和边框；沿用平台色板、原有按钮和单选面板。只调整日历局部样式，保留六行、尺寸、滚动与日期规则。开发与实际发布资源上的完整日历浏览器场景通过，已查看普通及打开选择面板的截图；发布截图 `/tmp/task-calendar-motion-OUBu6w/one-row.png`、`/tmp/task-day-picker-WxsE4F/month-menu.png`。回执 `.local/task-calendar-period-deploy-K1Gu2T/deployed.json`；资源 `index-CDszlucH.js` / `index-B7Cg0I9O.css`。前端 healthy，入口、后端健康及迁移检查通过，后端、日期 worker、数据库未重启；测试使用 mock API。

当前规则：连续跟手、整周限位。每次滚轮输入将目标推进一周，像素／行／页单位及距离大小只决定方向。移除逐条播放队列，新输入立即接管当前动画，并从屏幕正在显示的位置平滑接续；按输入间隔缩短为 40–90ms 的过渡。反向时取消原方向未完成的行程，直接朝可见位置的反向周边界运动。停手后不再补播其他动画，只结束当前短过渡并整周对齐，不增加惯性或吸附。年月、今天和键盘定位同样可打断动画。条带只保留可见行及目标六周，不随滚动累积 DOM；业务日期、计数、选择及画布定位规则保持不变。下方各版本说明为历史记录，以此规则为准。

跟手限位版本已部署：`.local/task-calendar-responsive-deploy-dJ6Tzv/deployed.json`，资源 `index-CcDLbn5X.js` / `index-CR0LqxL9.css`。6 项相关单元测试通过；正式构建及实际发布资源的完整日历浏览器场景通过。覆盖动画中立即改目标且日期位置连续、快速输入十次、多帧连续滚动、停手无补播、远目标未到达时直接反向、今天中断滚动，以及原日期、年月、键盘、备忘录、画布定位和跨年默认进入。发布资源的快速十次输入样本约 88ms 完成（mock 数据，不代表所有设备性能）。截图 `/tmp/task-calendar-motion-RKQYcK/one-row.png`、`/tmp/task-day-picker-gMtnhW/panel.png`。开发服务测试在末尾重载跨年场景曾出现空白，正式构建及发布资源的完整复验通过。前端 healthy，入口、后端健康与迁移检查通过，后端、日期 worker、数据库未重启；浏览器使用 mock API，未写线上业务数据。

连续输入修复已部署：`.local/task-calendar-continuous-deploy-0xdD0M/deployed.json`，资源 `index-f3Vn6fuk.js` / `index-CR0LqxL9.css`。6 项相关单元测试通过；开发资源及正式发布资源的完整日历浏览器场景均通过。新增覆盖动画中连续输入三次累计三周、反向连续输入不丢失、每步恰好一行；原日期选择、年月切换、今天、键盘、备忘录及画布定位场景通过。发布截图 `/tmp/task-calendar-motion-05PbWC/one-row.png`、`/tmp/task-day-picker-j6Y8ec/panel.png`。浏览器使用 mock API，未改线上业务数据；前端 healthy、入口和后端健康接口及迁移检查通过，后端、日期 worker、数据库未重启。

逐行版本已部署：`.local/task-calendar-row-deploy-CB1QRK/deployed.json`，资源 `index-DVjrYnKc.js` / `index-CR0LqxL9.css`。6 项相关单元测试、日历与备忘录浏览器场景通过；发布资源上的完整日历场景复验通过。已核对动画中途位置、正反方向每步恰好一行、大小及不同单位输入、惯性合并、新操作逐行播放、结束后没有吸附动画，日期选择、年月、今天、键盘与右侧画布位置均保留。发布截图 `/tmp/task-calendar-motion-IPzVpL/one-row.png`、`/tmp/task-day-picker-qovNGh/panel.png`。浏览器均用 mock API，未改线上业务数据；前端 healthy、入口和健康接口及迁移检查通过，任务后端、日期 worker、数据库未重启。

连续滚动规则（替代下方早期“每次手势一周”）：滚轮／触控板的每次距离输入都用于移动日期，允许跨多行及停在行中间；停止输入 180ms 后才缓动吸附最近的周边界。新的滚动可打断吸附，接续当前屏幕位置；滚动期间按帧合并输入、跨整周时重设缓冲基准，日期在屏幕上保持连续，不为已滚过的周累积 DOM。只多计算可见六周前后各一周的任务数量。年月导航、今天、键盘、默认进入与任务日期规则保持不变。

普通鼠标滚轮同样按帧平滑跟随累计距离，按时间计算跟随幅度，避免每个离散滚轮事件直接跳动多行；持续输入时不启动整行吸附。触控板的小幅及惯性输入也继续累计，最后才对齐整周。

连续平滑滚动已部署：最终回执 `.local/task-calendar-follow-deploy-vKqJYH/deployed.json`，资源 `index-G6HqkzHS.js` / `index-B9QB0EBW.css`。6 项相关单元测试、备忘录浏览器场景通过；构建产物和最终发布资源上的日历完整浏览器场景均通过。验证连续跨多周、小幅滚动时的行间位置、鼠标离散事件之间平滑跟随、输入停止前不吸附、大于六周的滚动、正反向、行／页单位、打断吸附、日期数量与原日期操作。开发服务器测试曾在重载时偶发空白，验收使用构建产物及最终发布资源的完整场景结果。发布截图 `/tmp/task-calendar-motion-96WodQ/settled.png`、`/tmp/task-day-picker-z17AeD/panel.png`。所有浏览器数据均为 mock，未写线上业务数据；前端 healthy，入口、后端健康接口及迁移检查通过，任务后端、日期 worker、数据库未重启。

日历滑动调整：用固定六行窗口承载连续周条带；滚轮每个手势缓动一周，停止时吸附整行，上／下月及年月跳转同样滑动过渡。过渡时共享周保留同一日期按钮，不复制重叠日期；快速操作等待当前段收尾后衔接最新范围，卸载时取消动画。PageUp／PageDown 在滑动后恢复日期焦点；系统减少动态效果时跳过动画。任务日期、默认今天、月初第一行、画布定位和备忘录规则不变。

滑动版本已部署：回执 `.local/task-calendar-scroll-deploy-NMkdY0/deployed.json`，资源 `index-C0MiuBOd.js` / `index-D65CBdhR.css`。日历、备忘录浏览器场景通过，实际发布资源上的日历完整场景复验通过；验证中途日期位置连续变化、一周位移、结束后六行与边界对齐、惯性限一周、连续滚动与快速反向切月、PageUp／PageDown 焦点、减少动态效果，以及右侧任务位置不变。发布截图 `/tmp/task-calendar-motion-JZ7TGd/mid-scroll.png`、`/tmp/task-day-picker-dVEaiF/panel.png`。测试使用 mock API，未写生产业务数据。前端构建通过、容器 healthy，入口、后端健康接口及迁移检查正常；任务后端、日期 worker、数据库未重启。

默认进入规则调整：每次初始化个人工作视图，按当前业务日期选中今天，日历从本月 1 号所在的周一开始，确保 1 号在第一行；忽略以前保存的日期、备忘录选中及浏览位置。旧偏好中的任务／标签展开状态继续恢复。当前访问期间的浏览、选择、保存和数据刷新保持原日期；搜索或任务位置跳转的明确日期优先，跳转失败恢复原日期和浏览范围。14 项相关单元测试、日历／备忘录／跨视图位置导航 3 项浏览器场景通过，覆盖退出后重进、月初为星期日、跨年、分支展开记忆、任务完成后刷新以及历史位置跳转失败后的回退。

默认进入规则已部署：回执 `.local/task-calendar-entry-deploy-QZ52zN/deployed.json`，发布资源 `index-ypS2699a.js` / `index-DNjlmX74.css`。实际发布资源上的完整日历浏览器场景复验通过；已检查月初为星期日、跨年两张截图 `/tmp/task-day-picker-ZvABB3/entry-2026-11-01.png`、`/tmp/task-day-picker-ZvABB3/entry-2027-01-19.png`，默认选中当天且本月 1 号均位于第一行。浏览器使用 mock API，未写入线上业务数据。前端容器 healthy，入口、后端健康接口及迁移检查通过；任务后端、日期 worker、数据库启动时间均未改变。

同日非本月日期降色：日期数字和任务数量从通用蓝灰色 `#64748b` 改为局部中性浅灰 `#a1a1aa`，本月日期、周次、今天与选中状态保持原配色。浏览器日历场景通过，截图 `/tmp/task-day-picker-JHAvWh/panel.png`。前端已构建部署，回执 `.local/task-calendar-muted-deploy-ZiIDE6/deployed.json`；实际入口已引用 `index-s_ELdHm5.js` / `index-Ncr6UG4a.css`，发布样式的颜色值核对通过。容器 healthy，入口、健康接口、迁移检查通过，任务后端、日期 worker、数据库未重启。

连续网格版本已部署：`.local/task-calendar-grid-deploy-TgJFnQ/deployed.json`，资源 `index-BCFvHkNM.js` / `index-DM4KAK6h.css`。前端构建通过、容器 healthy，入口、健康接口及迁移状态正常；实际发布资源的日历浏览器场景复验通过，截图 `/tmp/task-day-picker-2JubFj/panel.png`。任务后端、日期 worker、数据库未重启。

同日连续网格优化：移除日期格之间的间隙和重复边线，日期与周次合为一张连续表格，格子共用浅灰分隔线。周次列浅灰底，本周整行浅蓝底、淡蓝外框；今天实心蓝色，普通选中日期只保留单层蓝边，鼠标选中今天不再叠白色内框（键盘焦点仍可辨识）。任务数量采用辅助文字色，顶部布局高度由 86px 收紧至 74px；网格总高度与布局算法保持一致。11 项相关单元测试、日历与备忘录浏览器场景通过，检查了日期切换、滚动、跨年、键盘、视角稳定及备忘录。截图 `/tmp/task-day-picker-z1kReN/today-and-selection.png`、`/tmp/task-memo-Cx3Gov/memo.png`。

周次列版本已部署：`.local/task-calendar-weeks-deploy-9Q2sp0/deployed.json`，资源 `index-CTMgeSms.js` / `index-B-SZ7_J_.css`。前端构建通过、容器 healthy，入口及迁移状态检查正常；发布资源上的日历浏览器场景复验通过（截图 `/tmp/task-day-picker-zHTMCX/panel.png`）。任务后端、日期 worker、数据库没有重启。

同日周次列调整：日历由 336px 加宽至 392px，左侧新增 48px 周次列，显示每行对应的“第几周”；复用现有 ISO 周计算，跨年日期按周所属年份编号。今天所在的一整周（含周次和七个日期）使用蓝色细外框，其余日期的常驻灰色细框保留。周次仅作标识，不新增选择动作；日期按钮顺序、滚轮逐周浏览、键盘、备忘录及视角锚定保持原规则。20 项相关单元测试、日历与备忘录 2 项浏览器场景通过；截图 `/tmp/task-day-picker-tV2vpY/panel.png`。

同日日期格边界调整：按用户截图，将原悬停时的 1px 灰色细方框设为每个日期格的常驻边框，复用 `--task-border-strong`；白底、间距、今天和选中日期的蓝色强调不变。日历浏览器场景通过，截图 `/tmp/task-day-picker-85XSPX/panel.png`。前端已构建部署，回执 `.local/task-calendar-cells-deploy-XFVN8z/deployed.json`；资源 `index-DUAutct1.js` / `index-DKlMdX3o.css`。容器 healthy，入口、健康接口及迁移状态检查通过，任务后端、日期 worker、数据库未重启。

日历定位修复已部署：回执 `.local/task-calendar-anchor-deploy-TSy8Mt/deployed.json`，资源 `index-DqhUd4Mg.js` / `index-B_Ff0S3b.css`。发布资源上的完整日历浏览器场景复验通过，截图 `/tmp/task-day-picker-H86DlJ/panel.png`。前端 healthy、入口及健康接口正常、迁移检查通过；任务后端、日期 worker、数据库启动时间未改变。

同日修复切换日期时日历漂移：原画布按整棵树宽高自动居中、缩放，不同日期任务量不同会移动日历；回归场景复现了约 171px 横向位移。现在用日历卡自身坐标补偿任务分支布局变化，保持屏幕位置和比例，后续节点尺寸测量也沿用同一基准；日历控制项不再触发自动移入可见区。保留手动平移、缩放、搜索主动定位和普通树行为。14 项相关单元测试、日历／备忘录／普通脑图拖拽 3 项浏览器场景通过，涵盖密集任务与空任务日期切换、今天、键盘、日期右键、手动拖动缩放以及日历部分移出屏幕后的日期切换。浏览器均用 mock API；前端构建通过。

原年月周卡和星期列表合并为六行、七列的自定义日历。每次滚动手势移动一周，支持连续跨月、跨年；顶部年月按可见六行中日期数量最多的月份判断，数量相同取靠上的月份（10月19日根据反馈调整）。最终样式参考 Windows 日历，保留平台白底：本月日期深色、相邻月灰字，普通日期不加粗、不铺背景。今天蓝底白字方格，选中的其他日期用蓝色方框，日期下继续显示任务数量。年月采用普通深色文字，右侧上下箭头分别浏览上个月、下个月。分别点击年份、月份可独立选择并保留另一个字段。

滚动和年月选择只改变浏览范围，点击具体日期才切换任务。保留今天、每日任务数量、日期右键、任务模式、连续新增、搜索定位和日期折叠记忆。备忘录固定在日历底部，独立于日期。浏览位置也按用户及视图保存。

实现范围仅任务应用前端：日期计算在 `taskCalendar.js`，导航组件为 `TaskCalendarNavigator.vue`，画布投影保留所选日期或备忘录原 ID 和子节点。日历计数复用原日期投影，仅计算可见 42 日；滚动不重新生成选中日任务树、不重新遍历折叠状态。后端接口、任务主动显示／携带、权限、数据库不作调整。

验证：日期边界、跨年、闰日、每日计数一致性、固定日历布局、浏览记忆的单元测试；浏览器验证逐周滚动与惯性、年月独立选择、新年份日期选择、今天、方向键、日期右键、连续新增、完成／重启、搜索、备忘录、刷新恢复。另跑原日期主动显示、任务转标签、剪切引用菜单及草稿导航回归。截图覆盖 1440×960 和 1024×768。部署只更新 `task-management-frontend`。

结果：71 项相关单元测试、7 项浏览器场景通过；部署后再次针对实际发布的前端资源运行日历浏览器场景，通过。所有浏览器场景使用隔离登录上下文和 mock API，没有创建线上测试任务。容器 healthy，入口和健康接口正常，迁移检查通过；后端、日期工作进程、数据库启动时间均未改变。

部署回执：`.local/task-calendar-deploy-iKnVhe/deployed.json`。发布资源：`index-gOGqTSCf.js` / `index-BozzYglS.css`。发布版本截图：`/tmp/task-day-picker-6oUG7z/panel.png`、`compact.png`、`month-menu.png`。

同日月份识别优化：改为统计六行日期所属月份，最多者作为标题年月及底衬范围，21／21 平局固定取靠上的月份。本月连续浅灰蓝底、深色稍加粗日期，相邻月白底灰字；单日选中和今天保留蓝色。3 项日历单元测试通过，覆盖跨年、闰日、平局和切年月稳定性；原日历浏览器场景在开发及发布资源上均通过。检查了 1440×960、1024×768 截图。前端构建成功、容器 healthy，后端及数据库没有重启。新部署回执：`.local/task-calendar-month-deploy-vqvAjK/deployed.json`；资源 `index-D74FMcys.js` / `index-DcUVGpLg.css`；发布截图 `/tmp/task-day-picker-QKxOQv/panel.png`。

同日白底 Windows 样式调整：移除本月底衬与普通日期加粗，用深浅文字区分月份。今天蓝底白字方格，选中的其他日期为蓝色方框；单格含日期数字及任务数量，两者均在高亮范围内。年月改为常规深色文字，右侧增加上个月／下个月箭头，只浏览、不切换任务；保留年份月份独立选择与原有逐周滚动。复用平台色板与单选组件。日历、备忘录两项浏览器场景通过，覆盖跨年翻月；发布资源上的日历场景复验通过。检查了 1440×960、1024×768 及今天与其他选中日同时存在的截图。构建通过、容器 healthy，后端及数据库没有重启。部署回执 `.local/task-calendar-white-deploy-Yu3jDc/deployed.json`；发布资源 `index-B3WdVM1L.js` / `index-B_Ff0S3b.css`；截图 `/tmp/task-day-picker-UZ4P0z/today-and-selection.png`。
