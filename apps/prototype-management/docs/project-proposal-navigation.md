# 管理桌面通过项目查看提议

## 入口与保留能力

内部平台和独立管理后台的桌面侧栏暂时隐藏“校方提议”。查看路径为“原型管理 → 校方原型管理 → 项目详情 → 提议列表”。项目内新增、查看、处理和删除，以及版本、原型附件预览中的新增入口继续沿用当前权限。

独立提议页及业务代码保留。校方账号的“我要提议”和宽度小于 768px 的原有界面不变，内部项目仍无提议功能。本改动没有新增后端接口、权限、模型或迁移。

## 旧地址兼容

仅在管理桌面启用，成功定位后使用 `replace` 替换当前历史条目：

| 旧地址 | 处理方式 |
| --- | --- |
| 独立 `#/proposals?proposal=<ID>`；内部 `/prototype-management/school-proposals/?proposal=<ID>` | 查询提议真实所属项目，再读取项目确认可访问，打开该项目提议页签及嵌套详情；忽略错误项目参数 |
| 独立 `?project=<ID>` 或 `?projectFilter=<ID>`；内部 `?proposal_project=<ID>`、`?filter_project=<ID>` 或 `?project=<ID>` | 校验项目后打开提议列表 |
| 独立 `?mode=new&project=<ID>&version=<ID>`；内部 `?proposal_mode=new&proposal_project=<ID>&proposal_version=<ID>` | 对有新增权限者保留新增表单和版本预选；无新增权限者只打开项目提议列表 |
| 未指定项目或提议（包括旧列表、内部旧 pool 地址、无项目的新增链接） | 返回校方项目列表；不把提议关键词、阶段、学校或分页当成项目筛选 |

新地址分别使用 `#/projects?project=<ID>&tab=proposals&proposal=<ID>` 和 `/prototype-management/?project=<ID>&tab=proposals&proposal=<ID>`。关闭详情沿用现有项目内导航，保留项目及提议页签。

提议或项目已删除、不可访问、登录失效或网络失败均显示明确提示，提供重试和返回项目列表。异步定位带取消与代次检查，导航、身份或视口变化后不采用旧结果。内部客户端不能中断的请求也受代次检查保护。身份变化沿用应用现有刷新/清理机制。

手机管理页面切换到桌面时，有未保存草稿先走现有确认，取消保留原表单；提交中等提交结束再定位。独立表单文本和待上传文件不写入 URL 或持久化存储。

## 维护位置

两端各自维护 `ui/legacy-proposal-navigation.js`、`components/LegacyProposalRedirect.vue`，无跨工程业务源码导入。独立端由 `pages/ProposalRoute.vue` 包裹原 `ProposalsPage.vue`；内部端在应用外壳保留旧路由解析并挂载定位组件。将来恢复导航时可以直接重新开放原独立提议页，不需要恢复已删除代码。

## 开发与验证

- 独立热开发：`http://172.16.100.21:5173/`
- 内部热开发：`http://172.16.100.21:5197/prototype-management/`
- 两端解析回归：在对应 frontend 执行 `node --test tests/legacy-proposal-navigation.test.mjs`。
- 浏览器使用真实开发前端、独立上下文及拦截的业务接口，所有写操作仅返回隔离响应，不写入生产数据。
- 临时脚本、截图及报告：`/tmp/project-proposals-navigation*`；预览新增回归：`/tmp/project-proposals-preview-regression.log`。
- 两端构建输出：`/tmp/proposal-project-proposals-build`、`/tmp/internal-project-proposals-build`。

本轮交付源码和热开发预览，不重建或重启生产容器。

## 本轮验收结果（2026-11-23）

| 检查 | 结果 |
| --- | --- |
| 独立端 `npm run typecheck`（随 `npm run build` 执行） | 通过 |
| 内部端 `npm run typecheck:school` | 通过 |
| 两端生产构建（输出至 `/tmp`） | 通过；保留原有大体积 chunk 提示 |
| 两端旧地址解析测试 | 每端 13 项通过 |
| 隔离 Playwright 场景 | 合计 50 项通过 |

浏览器覆盖独立本地管理员、关联查看/编辑/管理、内部平台对应身份，以及校方桌面和手机；使用 1024×768、1440×960、390×844。验证了真实项目定位、错误归属参数、旧列表/新增/详情地址、replace 历史、刷新和前进后退、404/403/503 及重试、身份/导航变化忽略旧请求、项目内新增 409 保留输入、删除确认与嵌套返回、版本新增，以及预览新增取消/失败重试/连续提交和原型状态保留。手机转桌面覆盖草稿确认的取消与放弃、提交中暂缓跳转。

同时修复内部项目提议列表在打开/关闭嵌套详情时不必要的重复加载；关闭与历史导航恢复对应提议行焦点，保持列表滚动位置，记录不在当前页时回到项目页签。调整仅落在本应用桌面实现，不修改共享抽屉。

汇总为 `/tmp/project-proposals-verification.json`；扩展场景与手机报告为 `/tmp/project-proposals-extra*/report.json`，截图位于 `/tmp/project-proposals-navigation/`、`/tmp/project-proposals-extra-remaining/` 和 `/tmp/preview-proposal-browser/`。浏览器权限与业务响应均为隔离夹具，未重新验证现有后端授权规则；本次未修改这些规则。验收无生产业务写入，也未重建生产容器。
