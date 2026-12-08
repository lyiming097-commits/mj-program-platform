# 财务报销首次服务器部署

- 来源：`program_resource/maijie-expense/`；正式源码：`apps/maijie-expense/`。
- 环境：`server.env.docker`，使用正式部署脚本 `scripts/app-deploy.sh`。
- 对外入口：`https://oa.hzmaijie.com:4433/maijie-expense/`。
- 独立网络：`198.19.36.0/24`、`198.19.37.0/24`，由平台网络分配逻辑分配并校验。
- 前端、后端、PostgreSQL、Auth、网关和 Portal 的健康检查全部正常；14 个业务 migration 已应用，没有待执行迁移。

## 数据与访问范围

保留提供的原始源码目录，服务器版本排除了本地 `node_modules`、`dist`、数据库、上传文件、OCR 验证素材、排行演示数据及预览组件、演示报销导入命令与对应测试。费用类别和公司开票信息属于模块默认配置，予以保留。

部署前确认同名数据库和媒体卷为空；部署后只读检查所有 10 个业务模型记录数均为 0，上传文件数为 0。没有运行任何演示导入。首次部署时权限配置为空，平台白名单保留配置入口。

所有非公开报销 API 通过 `ExpenseAccessMiddleware` 检查当前有效身份：普通用户须属于权限设置中至少一个角色的实际生效人员。部门、含下级部门及角色内排除规则生效。权限按代理目标计算，不继承操作者权限；Auth 返回的 `canUseSystemAdmin` 保留白名单访问和配置能力。

未授权用户收到 HTTP 403 / `EXPENSE_ACCESS_REQUIRED`，页面显示访问权限提示并提供返回工作台按钮，保留平台登录状态。原有单据范围和角色操作权限继续由后端检查。

## 接入修复与验证

补充当前共享界面所需的 `@lucide/vue` 依赖及构建别名；兼容共享顶部栏的多根节点，避免启动时 DOM 查询导致页面卡在加载状态。使用 Auth 最终计算的白名单能力，允许白名单代理目标保留自身能力。

- Node.js 22 前端构建通过，106 项前端测试通过。
- Python 3.11 和独立临时 PostgreSQL 中，Django check、迁移一致性检查及 96 项后端测试通过，包含访问限制与并发测试。
- 无网络环境中，本地 OCR 模型初始化及测试图片识别通过；测试图片未写入正式卷。
- 正式前端浏览器检查使用模拟 API 和隔离会话，覆盖桌面 1440×960、手机 390×844：未授权用户被阻止、登录保留、预览参数不可绕过、白名单代理目标可见配置入口。
- 正式服务只读检查：生产 DEBUG 关闭、PostgreSQL 正常、业务记录及媒体为空、无待执行迁移；Auth 拒绝无效 Token，组织 API 连接正常。
- HTTPS 页面与单据子路径返回 200，readiness 返回数据库正常，未登录 session API 返回 401；平台 manifest 和真实 Secret 校验通过。
- 临时测试容器及数据库网络已删除。验证日志与截图保存在 `.local/maijie-expense-deploy/`。

发布后，由白名单管理员在“审批设置 → 报销权限分配”中配置允许预览的人员；未授权的普通用户不能访问报销业务页面或 API。

## 门户入口补充验证

门户桌面“财务管理”原先仍显示写死的“财务报销（未开发）”占位项。现已关联真实 `maijie-expense` 模块，侧栏按负责人标注为“财务报销（鲍）”，首页卡片为“财务报销”；点击在门户标签页内打开报销应用，重复点击复用同一标签。

门户生产构建和 23 项导航测试通过。使用 `server.env.docker` 仅重建并更新 `portal-frontend`，保留上一版镜像供回退；门户、报销与网关服务健康。线上浏览器以隔离会话、模拟认证响应及真实门户注册数据，验证了侧栏名称、启用入口、实际报销 iframe 加载及登录状态保留。真实 HTTPS 门户、报销页面与 readiness 均返回 200，未登录报销 session API 返回 401。截图和日志保存在 `.local/maijie-expense-deploy/portal-*.png` 和对应日志文件。

## 报销嵌入外壳修复

报销页面在桌面门户的 `data-portal-embed="true"` iframe 内复用外层顶栏，不再渲染第二层顶栏，工作区顶部偏移归零；独立访问和手机端保留原有顶栏。修复仅位于报销前端，没有改变后端访问规则。

Node.js 22 Docker 生产构建通过，使用隔离临时前端容器验证后，仅更新正式 `maijie-expense-frontend`，上一版镜像保留供回退。发布后的真实页面资源再次通过浏览器检查：门户 1440×960 和 1024×768 只显示一个顶栏、无顶部空白；侧栏切换和未保存确认正常；独立访问 1440×960、手机 390×844 保留顶栏，手机菜单正常。认证及业务 API 使用隔离模拟响应，未写入生产数据。验证日志为 `.local/maijie-expense-deploy/expense-shell-live-check.log`，截图为同目录 `expense-shell-*.png`；临时前端容器已移除。

## 保存权限的来源校验修复

外网 HTTPS 请求经内部 HTTP 链路到达报销后端时，原版来源校验把正常的 `https://oa.hzmaijie.com:4433` 写请求误判为跨域，返回 `CROSS_ORIGIN_WRITE_BLOCKED`。报销适配层现与 starter-app 一致，启用共享中间件的 `allow_trusted_origins`，接受服务器 `DJANGO_CSRF_TRUSTED_ORIGINS` 明确列出的完整来源。未修改平台共享源码、Auth、Portal、网关或服务器来源列表。

新增回归覆盖 Cookie 登录的白名单权限保存、HTTPS 端口、转发头、Referer 回退、webview 来源、错误端口、未信任子域、跨站标记、无来源 Cookie 请求、未登录、未配置权限及配置版本冲突。原版正常保存用例返回 403；修复后镜像内 22 项来源与访问测试通过。源码目录的共享包自动定位路径另经 9 项来源测试验证，测试全部使用隔离内存数据库、无网络、无生产 Secret 和卷。

仅更新 `maijie-expense-backend`。服务器 Docker Compose 2.5.0 的 `up --no-deps` 在启动阶段误报缺少已运行的数据库服务；已通过 `up --no-start --no-deps --no-build` 仅重建报销后端，再显式启动该容器并等待健康检查。上一版镜像保留为 `mj_program/maijie-expense-backend:rollback-write-origin-20261010`。最终后端镜像为 `sha256:27c340b6403347fe00f17b543e1fbd35a9d0de429a783bcbf8ae6878434d5de0`。

真实 HTTPS 浏览器使用自动生成的同源 Origin 发起无登录 PUT，现通过来源检查并返回预期 401 / `MISSING_AUTH_TOKEN`；未信任子域、错误端口、空来源、伪造同源标记和跨站请求仍返回 403 / `CROSS_ORIGIN_WRITE_BLOCKED`。真实 Referer 回退和 readiness 检查通过。验证没有代替用户写入任何正式权限，日志为 `.local/maijie-expense-deploy/write-origin-live-check.log`。

## 费用承担人搜索选择

桌面“费用承担人”改用共享 `PlatformDetailDrawer` 展示搜索列表，每页 20 人。使用 Auth 快照中的姓名、人员 ID、部门、拼音和首字母搜索；选择按人员 ID 区分同名人员，并同步填写承担部门，保存接口仍传原有姓名和部门字段。手机端保留原有选择控件。真实组织快照的 147 人均具备拼音和首字母；大目录验证的 503 人仅存在于隔离浏览器脚本。

Node.js 22 生产构建及 8 项相关前端测试通过。正式外网资源经浏览器验证 1440×960、1024×768 和 390×844：分页、姓名/ID/部门/拼音搜索、空结果、同名人员部门、焦点归还、键盘退出、焦点约束、完整遮罩点击、跨界拖动不关闭及原有保存字段均通过，门户仍只有一个顶栏。业务与认证 API 使用隔离模拟响应，未写入生产单据。

仅更新 `maijie-expense-frontend`，最终镜像为 `sha256:94f5d2bc9062813016376651a5395979538639b13363db4fdcf14ad6de218632`；上一版保留为 `mj_program/maijie-expense-frontend:rollback-employee-picker-20261010`。验证日志为 `.local/maijie-expense-deploy/employee-picker-live-check.log`，截图为同目录 `employee-picker-1440.png` 和 `employee-picker-1024.png`。临时验证容器已移除。

全平台遮罩静态检查仍报告原版报销组件的 18 处旧事件绑定；本次新增人员抽屉复用共享组件，实际完整点击和跨界拖动检查通过。本次未扩展到其他报销浮层改造。

两项更新后的只读生产检查：报销前端、后端、数据库与网关均健康；10 个业务模型仍为 0 条记录、上传文件为 0、没有待执行迁移，生产 DEBUG 关闭。

## 人员抽屉底栏与公共侧栏修正

按用户反馈删除人员选择抽屉底部的“取消”操作行，底部只保留分页；选中人员、右上角关闭、Escape 和完整遮罩点击仍可结束选择。关闭而未选择时保留原费用承担人，键盘焦点循环和关闭后焦点归还仍正常。

报销原本已使用 `PlatformSidebar`，但嵌入门户时的局部 CSS 隐藏了公共模块标题，且桌面额外启用了返回按钮。现移除标题隐藏规则，桌面使用公共组件默认的图标、标题、菜单和布局，模块标题为“财务报销（鲍）”，不再添加副标题或底部返回操作。共享 `--platform-shell-top-inset` 由当前报销顶栏偏移派生：门户内为 0，独立访问为 56px，避免独立页面标题被顶栏遮住。手机菜单保留原有标题、副标题和返回入口。未修改共享组件、Portal、后端或权限策略。

Node.js 22 生产构建与 8 项现有相关前端测试通过。发布前及正式 HTTPS 资源的隔离浏览器验证覆盖门户 1440×960、1024×768、独立页面 1440×960 和手机 390×844：公共侧栏标题正常，宽度 216px、菜单行高 40px、桌面无底部返回按钮；门户仍只有外层顶栏，工作区没有额外顶部空白；导航和未保存确认通过。人员抽屉只含分页底栏，搜索、分页、关闭、焦点约束、完整遮罩点击和保存字段保持正常。认证和业务 API 均使用隔离模拟响应，没有写入正式数据。

仅重建并更新 `maijie-expense-frontend`，上一版镜像保留为 `mj_program/maijie-expense-frontend:rollback-sidebar-20261010`。生产构建与部署日志为 `.local/maijie-expense-deploy/sidebar-build.log`、`sidebar-deploy.log`；浏览器结果为同目录 `sidebar-shell-live-check.log`、`sidebar-picker-live-check.log`，截图为 `expense-shell-*.png` 和 `employee-picker-*.png`。临时验证容器已移除。

## 后台标签加载导致的重复顶栏

在真实门户恢复多个标签、报销标签初始处于后台的情况下复现：报销 iframe 启动时宽度为 0，`matchMedia('(min-width: 768px)')` 返回 false，但 `data-portal-embed` 已为 true。原代码将这两个条件一次性合并为常量，导致切回报销后即使宽度恢复到 1440px，内部顶栏仍保留；刷新时页面已可见，才正确隐藏。基线复现记录为 `.local/maijie-expense-deploy/embed-lifecycle-baseline.log`，截图为 `embed-duplicate-topbar-baseline.png`。

报销现在依据门户明确设置的 iframe 嵌入标记确定顶栏归属，不再把启动宽度作为判断条件。后台加载、切换标签或缩放都复用门户顶栏；工作区窄屏偏移同样使用当前外壳变量。未标记 iframe、独立页面和真实手机访问保留报销顶栏。桌面公共侧栏标题同时改为“财务报销”。修改仅位于报销应用，没有修改门户或共享组件。

Node.js 22 生产构建通过。候选资源和部署后的真实 HTTPS 资源均通过隔离浏览器验证：1440px、1024px 恢复后台标签并激活，反复切换 CRM/报销三轮保留未保存草稿，缩小至 700px 再恢复，首次从门户首页打开，均只有外层顶栏且报销工作区偏移为 0；未标记 iframe保留内部顶栏。独立桌面、390px 手机导航、公共侧栏和未保存确认回归通过。认证与业务 API 使用隔离模拟响应，CRM 页面使用隔离导航占位，没有生产数据写入。

仅更新 `maijie-expense-frontend`，回退镜像为 `mj_program/maijie-expense-frontend:rollback-embed-lifecycle-20261010`。发布日志为 `.local/maijie-expense-deploy/embed-lifecycle-deploy.log`，线上结果为 `embed-lifecycle-live-check.log` 与 `embed-shell-live-check.log`，截图为 `embed-lifecycle-1440.png`、`embed-lifecycle-1024.png`。临时验证容器已移除。已打开的旧页面需在保存内容后重新加载新版资源。

## 桌面滚动条统一调细

报销模块桌面的纵向、横向滚动条统一使用灰色圆角滑块、透明轨道及深灰悬停状态。Chromium/WebKit 中宽度与高度均为 6px，其他浏览器使用原生 `thin` 回退；表格底部独立滚动条区域由 16px 缩至 10px。应用文档的统一样式同时覆盖传送到 body 的人员抽屉、单据详情和下拉菜单，移除这些组件的桌面独立粗细覆盖。手机端原有样式与表格内部有意隐藏的重复滚动条保持原样，未修改公共组件。

Node.js 22 生产构建通过。候选资源与部署后的真实 HTTPS 资源均在隔离浏览器中验证 1440×960、1024×768：人员抽屉、长部门下拉列表与单据详情实际纵向溢出时占用 6px；费用明细及收窄后的详情表格横向滚动条占用 6px，滑块拖动、键盘滚动和表格位置同步通过。滚轮滚动正常，页面没有整体横向溢出，门户仍只有一个顶栏。390×844 手机检查确认原有人员选择菜单、滚动条尺寸、导航和表格滚动正常。验证脚本显式保留浏览器原生滚动条以核对尺寸；认证与业务 API 均使用模拟响应，没有生产数据写入或浏览器错误。

仅重建并更新 `maijie-expense-frontend`，镜像为 `sha256:cf5a27d49105380771330567ee3de2d147b8873055e5d27b48b379e06066688c`，回退镜像保留为 `mj_program/maijie-expense-frontend:rollback-scrollbars-20261010`。构建、发布与线上验证记录为 `.local/maijie-expense-deploy/scrollbar-build.log`、`scrollbar-deploy.log`、`scrollbar-live-check.log`，截图为同目录 `scrollbar-live-personnel-*.png`、`scrollbar-live-application-*.png` 与 `scrollbar-live-detail-*.png`。临时验证容器已移除。已打开页面需先保存内容，再刷新加载新样式。

## 检查问题修复与前后端发布

修复检查记录 B1–B5：保存/提交/审批/加签/设置保存期间保护导航，按页面代次和身份丢弃迟到的编辑响应；流程目标统一检查有效模块访问权限；CSV 导出中和公式前缀；公司、承担人、承担部门、收款人按权威目录校验并保存稳定 ID；设置标签、侧栏、刷新和弹窗关闭保护草稿，失败与冲突保留 revision 和输入。所有自制遮罩使用公共完整点击指令，未保存确认使用公共组件。

迁移 `0015_expenseclaim_bearer_department_id_and_more` 只增加默认空的身份字段，不猜测历史人员 ID。迁移保留姓名、归属、费用明细、附件、审批记录；历史数据仍可查看。没有改动生产权限配置或导入测试数据。访问门禁继续按当前有效身份的报销角色及 Auth 白名单能力执行；其他无法核验白名单能力的流程目标必须先获得有效报销角色。

前端 115 项通过；后端隔离 PostgreSQL 115 项全部通过，包含真实并发和历史数据迁移回归。共享遮罩浏览器 9 项、CRM 4 项、商城浏览器回归及全仓库遮罩静态检查通过。跨应用遮罩套件仅 help 旧 `.fixed.inset-0` 定位器超时，未修改该应用；报销独立回归通过。

候选及真实线上静态资源均通过隔离浏览器验证：设置页切换/侧栏/刷新/保存冲突与弹窗跨界拖动，1440px 桌面和 390px 手机稳定人员 ID 与保存期间导航保护，CSV 公式处理。门户 1440px、1024px 后台标签恢复/激活、反复切换、缩放和首次进入仅保留外层顶栏。公共侧栏及独立桌面/手机导航回归通过。认证与业务接口全部模拟，没有生产业务数据写入。

仅更新 `maijie-expense-backend`、`maijie-expense-frontend`：

- 后端镜像：`sha256:ea318e38aefd94a95efab7e78114b5297c5177fcf168017b6a237e69b9fef050`。
- 前端镜像：`sha256:147e656363b11470c95329f385a731217320cb13fdb7a01887b6f0bc226ed474`。
- 回退标签：`mj_program/maijie-expense-backend:rollback-audit-repairs-20261010`、`mj_program/maijie-expense-frontend:rollback-audit-repairs-20261010`。回退旧代码时保留新增列，不反向删除身份字段。
- JS/CSS：`index-CPGhRfEE.js`、`index-DWSxESZJ.css`，与经过回归的候选构建一致。
- 线上 `0015` 已应用，报销前端/后端/数据库和网关均 healthy，公共 readiness 返回 200，未登录 session 请求返回 401。

构建/发布/验证日志为 `.local/maijie-expense-deploy/repair-*.log`；新增浏览器回归脚本位于 `frontend/scripts/audit-repairs.browser.mjs`。临时预览、测试数据库和网络已清理。已打开的旧页面请先保存内容，再刷新加载新版本。

## 人员选择入口统一（2026-10-12）

按后续使用反馈，报销模块内所有人员选择入口统一为可搜索、分页的人员抽屉：费用承担人、加签/改派审批人和流程节点指定人员均覆盖桌面与手机，不再使用大目录下拉框。抽屉沿用 `PlatformDetailDrawer`，按姓名、人员 ID、部门、全拼和首字母搜索，每页 20 人，稳定 ID 继续作为提交值；加载失败提供重试，选中、关闭、Escape、焦点归还和完整遮罩点击均保留。

本次前端构建通过，前端 115 项测试通过；隔离浏览器验证 1440×960、1024×768 和 390×844 的人员抽屉分页、搜索、键盘、焦点、跨界拖动及草稿字段，认证和业务 API 均为模拟响应，没有生产数据写入。

本次线上前端镜像为 `sha256:8285c5d863adad38168b7fec7e8c7c8155f5d398a5ae604fb92e96a38cb7bee1`，后端镜像为 `sha256:33faf468c81ccc4ee82869f0201db7fa51285a9298ed60f3bb0221deae5f8a53`；前后端容器均 healthy，线上未登录请求仍返回 401。

## 报表饼图悬停布局修正（2026-10-12）

分类行悬停或聚焦时原有 `translateX(3px)` 超出列表边界，列表的横向 overflow 自动变为可滚动。隔离浏览器在旧线上资源上复现内容宽 469px、容器宽 466px。桌面现在保持高亮行原位，分类列表只允许纵向滚动；饼图扇区、中心金额和分类高亮继续联动，手机样式未改。

前端生产构建和 4 项费用构成数据测试通过。候选及正式 HTTPS 资源的浏览器回归见 `frontend/scripts/composition-hover.browser.mjs`：1920、1440、1024px 的个人/部门/公司报表逐类悬停、键盘聚焦、扇区联动均无横向溢出，分类列表和面板高度、下方趋势图位置保持不变；16 类费用仍能纵向滚动至最后一类。390px 手机布局及聚焦行为与前一版对照一致。所有 API 使用隔离模拟响应，没有读取或写入生产业务数据。

本次前端镜像为 `sha256:8b027d85a6c3e32221fce31522c6856828a457ec43b86b30246cf71f63238c59`，后端沿用 `sha256:33faf468c81ccc4ee82869f0201db7fa51285a9298ed60f3bb0221deae5f8a53`。外网静态资源为 `index-C-3sR5i8.js`、`index-B05TClPO.css`；报销前端、后端、数据库和网关均 healthy，未登录 session 返回 401。验证截图保存在 `.codex-artifacts/expense-composition-hover-20261012/`。

## 数电 PDF 购买方识别优化（2026-10-12）

复现左右并排的数电发票中，整页文字排序将纵排“购买方信息”拆散、与“销售方信息”交错，导致原规则未识别购买方。现在依据 PDF 文字坐标及图像 OCR 框定位两方标签，限定购买方所在列提取名称，兼容纵排逐字标签、逐字定位的名称及公司名称换行。PDF 文字层能读取金额但缺少购买方时，图像 OCR 只补充购买方，不覆盖原文字层金额。

购买方名称规则统一限制在购买方区域；没有购买方、仅有销售方、空白名称标签或纯数字时保持缺失。同步修复官方空白版式曾将“名称”标签本身误识别为购买方的问题。公司默认抬头仍不作为 OCR 识别证据。

App 隔离容器内的独立虚拟环境执行 Django check 和 36 项 OCR、税务提示、识别接口相关测试，全部通过，测试数据库为内存 SQLite。无网络环境中使用真实 RapidOCR 引擎验证 15 个隔离样本：同版式文字层 PDF、换行/逐字名称 PDF、扫描 PDF、扫描换行 PDF、购买方为空的扫描 PDF、购买方为图片的混合文字层 PDF、6 张既有公开票据及 2 张官方空白版式。有效同版式样本识别完整购买方，空白购买方保留待补充，既有普通发票、专票和火车票字段保持一致。本次未获得用户原始 PDF，验证的是按截图版式构造的隔离 PDF 和已有公开素材；所有样本、结果和日志只保存在 `.codex-artifacts/expense-ocr-buyer-20261012/`，没有导入正式业务数据或上传卷。

仅构建、切换 `maijie-expense-backend`，使用 `server.env.docker` 和平台现有 Compose 运行时配置。当前 Compose 在 `up --no-deps --wait` 时出现依赖等待兼容问题，已恢复旧服务并改用现有单服务 `--no-start`、显式启动及健康检查方式完成发布。后端镜像为 `sha256:060ea0b9e1e70116b387702fa3d53250aec67330498e6dd359943bf257498b0c`，回退标签为 `mj_program/maijie-expense-backend:rollback-digital-buyer-20261012`；前端镜像保持饼图修正版。线上源码哈希与已验证源码一致，报销前端、后端、数据库和网关均 healthy，HTTPS readiness 返回 200，未登录 session 和 OCR 请求均返回 401。原单据识别结果不会自动重跑，重新上传票据可使用新版识别。

## 桌面 PDF 附件预览（2026-10-12）

参照竞品模块 `frontend/src/shared/PdfPreview.vue`，将 PDF.js 画布实现适配到报销本地组件，不跨 App 引入源码。原始票据和补充凭证的 PDF 文件名可直接点击预览，已保存单据和审批的附件入口也使用同一预览窗口。支持上一页/下一页、横竖页面完整适配、高分辨率画布、附件切换和下载原件。本地待上传文件直接读取 Blob；已保存附件经现有平台 API 客户端和授权下载接口读取，没有增加公开文件入口。

锁定 PDF.js 4.10.38，将 worker、中文 CMaps、标准字体及许可文件全部随前端发布，预览无需第三方服务。App 自有 Nginx 为 worker 的 `.mjs` 明确提供 JavaScript MIME；遵守现有平台 CSP，禁用 PDF.js 的动态表达式求值。读取失败可重试，损坏、加密和缺失附件有对应提示；关闭时清理渲染资源，迟到的读取响应不覆盖当前附件。桌面焦点约束、Escape 关闭最上层预览、完整遮罩点击和焦点归还均保留，关闭预览不丢失报销编辑内容。手机附件布局和入口保持既有行为。

宿主前端构建、Node.js 22 Docker 生产构建及 116 项前端测试通过；全仓库遮罩静态检查和共享遮罩浏览器 9 项通过。候选资源和发布后的真实 HTTPS 静态资源分别通过隔离浏览器验证：1440×960、1024×768 的认证附件读取、真实 worker/canvas、多页翻页边界、横竖页面适配、下载、焦点、嵌套关闭、跨界拖动、错误重试、损坏/缺失提示、快速切换文件和未保存本地附件预览；390×844 的原有手机附件行为回归通过。同版式中文发票样本完整渲染购买方、销售方及金额，无 CMap/字体加载错误，线上截图经人工核对。所有认证和业务 API 使用模拟响应，没有读取或写入生产业务单据、上传卷及权限配置。

仅更新 `maijie-expense-frontend`，以平台运行时配置和 `server.env.docker` 构建，持有平台变更锁，通过 `--no-start --no-deps --no-build` 重建目标服务后显式启动并等待健康检查。前端镜像为 `sha256:0236c9ad34d52e8e6d6d9737af1dbe72a72514dd5deed81f2781f7707fe01a01`，回退标签为 `mj_program/maijie-expense-frontend:rollback-pdf-preview-20261012`；后端保持 OCR 修正版 `sha256:060ea0b9e1e70116b387702fa3d53250aec67330498e6dd359943bf257498b0c`。线上入口资源为 `index-CKjcwdoC.js`、`index-J7RttKIM.css`，worker 为 `pdf.worker.min-yatZIOMy.mjs`；HTTPS 资源内容哈希与实际运行镜像一致，worker MIME 为 `application/javascript`，本地中文 CMap 和标准字体均返回 200。前端、后端、数据库和网关均 healthy，readiness 返回 200，未登录 session 与 OCR 请求返回 401。

构建、单元测试、候选/线上浏览器验证、发布和健康检查日志及截图保存在 `.codex-artifacts/expense-pdf-preview-20261012/`，回归脚本为 `frontend/scripts/pdf-preview.browser.mjs`。临时候选容器已移除；验证 PDF 仅留在隔离测试目录，未随 App 发布。已打开的旧页面请先保存内容，再刷新加载新版。

## PDF 附件预览入口明确化（2026-10-12）

此前桌面 PDF 预览仅通过蓝色文件名打开，附件行没有独立的文字操作，导致用户无法发现入口。现在原始票据和补充附件的 PDF 行在下载按钮左侧显示带图标的“预览”按钮，复用现有按钮样式、附件事件和 PDF 窗口，文件名点击仍可预览。缺失附件不提供此入口；手机原有显示和入口保持不变。

前端宿主和 Node.js 22 生产镜像构建通过，39 项相关前端测试通过。候选与真实线上资源的浏览器回归验证 1440×960、1024×768 中长中文 PDF 文件名、通用 MIME/大写扩展名、明确的预览文字、按钮完整位于附件行和可视区域、无横向溢出、原始/补充本地 PDF 预览、焦点归还和编辑内容保留；已有翻页、下载、中文字体、失败重试及多附件切换回归通过。390×844 手机原有行为通过。测试会话和业务 API 全部隔离模拟，没有生产业务数据读写。截图为 `.codex-artifacts/expense-pdf-preview-20261012/entry-live/pdf-attachment-entry-1440.png` 和 `pdf-attachment-entry-1024.png`，日志为同目录的 `entry-*.log`。

仅更新报销前端，镜像为 `sha256:d3c72febb12bfd5f5e09e7647af0cab6aa26cfc14a7a15aff22c57d1bb73e3d8`；回退标签为 `mj_program/maijie-expense-frontend:rollback-pdf-entry-20261012`。线上入口资源为 `index-CaOABrY4.js`、`index-CkpVKs19.css`，资源内容哈希与运行镜像一致。报销前端、后端、数据库与网关均 healthy，readiness 200，未登录 session/OCR 401。临时候选容器已移除。

## 钉钉入口与页面缓存检查（2026-10-12）

用户在钉钉里仍看不到预览入口。其提供的完整 `.pdf` 文件名符合现有 PDF 判断规则；生产运行镜像、外网 HTTPS 和网关本地入口均为已发布的新版。诊断时前端发布后的入口访问日志仅有隔离验证请求，没有观察到钉钉客户端重新加载入口的请求，因此旧窗口继续保留已加载页面是当前最可能的原因，尚未取得用户客户端重新进入后的结果，不能视为钉钉原生客户端验收。

App 自有 Nginx 的 HTML 入口、单据子路径及 SPA 回退现在发送 `Cache-Control: no-store, no-cache, must-revalidate`，防止后续入口页被继续缓存复用；带内容哈希的 JS/CSS、PDF worker 和字体仍保留长期缓存。此设置不会替换已经打开窗口里的旧 JavaScript，用户须先保存草稿，再刷新整个应用窗口或关闭后从钉钉工作台重新进入；单纯切换左侧模块或门户标签不会加载新代码。

使用用户给出的文件名和本地生成的测试 PDF 字节，在真实已部署的 Portal/报销静态资源中模拟钉钉桌面 UA、`workbench` 会话和 `DingTalkPC.env`：1440、1024、800px 内嵌工作台以及 1440px 后台标签恢复均显示明确的“预览”按钮、渲染 PDF、关闭后保留费用编辑内容并归还焦点。认证和业务 API 全部模拟，没有上传测试文件到生产。此验证为 Chromium 中模拟钉钉环境，不等同于操作用户的钉钉客户端。脚本与证据位于 `.codex-artifacts/expense-pdf-preview-20261012/dingtalk-preview-live.mjs`、`dingtalk-live.log` 和 `dingtalk/`。

Nginx 候选配置校验及候选/外网缓存头检查通过；前端正式构建通过，仅更新 `maijie-expense-frontend`。部署等待现有平台发布锁释放后执行，没有打断其他任务。新镜像为 `sha256:cd7fa7e49737c503fd90786106ec1f01849465b77d84836c3817d9448b8e4b33`，回退标签为 `mj_program/maijie-expense-frontend:rollback-pdf-cache-20261012`；业务 JS/CSS 哈希保持 `index-CaOABrY4.js`、`index-CkpVKs19.css`。发布后的上述内嵌回归通过，HTML 缓存头生效，静态资源与运行镜像内容一致；报销前端/后端/数据库和网关 healthy，readiness 200，未登录 session/OCR 401。缓存检查与发布日志为同证据目录下的 `cache-*.log`，临时候选容器已移除。

## 钉钉旧子页面未更新：版本入口发布（2026-10-12）

继续核对外层 HTTPS 代理与真实钉钉访问记录后确认：用户实际入口为
`oa.hzmaijie.com:4433`，上游指向本机 `172.16.100.21:18080`，Portal 的真实模块登记
也指向本机报销服务。客户端 UA 为 Windows DingTalk 8.5.5 / Chrome 133。
该客户端最后一次请求报销业务 JS 是 10 月 10 日 21:57:38（上海时间）的
`index-CPGhRfEE.js`；10 月 12 日 08:38:11 报销 HTML 仍返回 304。
随后包括 12:35 的多次刷新都有门户 HTML、模块清单和报销 session 请求，
却没有报销 HTML 或新版静态资源请求。不能再将这种情况解释为用户未刷新；
刷新门户并没有使既有客户端放弃保存的报销入口。

从上述确切旧镜像 `147e656363b11470c95329f385a731217320cb13fdb7a01887b6f0bc226ed474`
取出静态页面进行隔离验证，复现了截图中没有“本软件优化建议”的菜单，
该旧版也没有 PDF 预览操作。此前添加的 no-store 响应头只有客户端实际请求
新版入口后才能生效，无法直接替换其已经保存的旧 HTML。

将本 App 的 manifest `portal.path` 更新为
`/maijie-expense/release-20261012-pdf/`，使用新路径绕过已有旧入口。
通过正式生成器生成候选注册表并逐项比较，只允许这一项变化；其他 App 元数据、
网关路由和服务定义均一致。持有平台发布锁后发布生成的注册表，再重启既有
Portal 后端镜像以重新挂载原子更新的注册表文件，模块接口确认返回新路径。
此发布不需要重建报销业务镜像。Portal 后端仍为
`sha256:7dcc4354585a32e831f3024df77a794e3dbf7cdee686278286c9d6b8b21549bc`，
报销前后端保持上一节的版本。没有修改 Portal、Auth 或网关源码。

隔离 HTTP 服务提供旧/新实际镜像的静态文件及模拟业务接口，浏览器启用真实 HTTP
缓存，没有使用会禁用缓存的 Playwright 请求拦截：预先缓存旧报销 HTML，
再次打开门户时旧 JS 和缺失的建议菜单仍可复现；换成真实已发布的模块路径后，
浏览器重新请求报销 HTML、加载 `index-CaOABrY4.js`，显示建议菜单和费用明细详情
里的“预览”，成功绘制 PDF，并验证 Escape 与焦点归还。使用了用户给出的
完整文件名、隔离生成的 PDF 字节和 1.25 的设备缩放；没有读取用户票据或写生产业务数据。
这是浏览器缓存回归，仍不等同于原生钉钉客户端验收。

新版本入口、原根入口和单据路径外网均返回 200 及 no-store，HTML 哈希相同；
线上资源内容与当前运行镜像一致，报销前后端、数据库、网关和 Portal 后端健康，
未登录业务访问仍被拒绝。脱敏真实访问记录及验证证据位于
`.codex-artifacts/expense-pdf-preview-20261012/client-entry-evidence.json`、
`versioned-entry-cache.log`、`cache-regression/`、`entry-registry-deploy.log`、
`versioned-entry-health.log` 和 `versioned-entry-live.log`。
回退注册表保存在同目录 `entry-registry-before.json`；回退时恢复本 App 入口后
重新生成、发布注册表并重新挂载 Portal 后端，不能覆盖其他任务后来发布的注册表变化。

用户随后在原生钉钉窗口刷新，明确确认“本软件优化建议”和 PDF“预览”两个入口
均已出现，完成客户端入口验收。
