# 开发管理统一桌面界面（2026-11-26）

发布状态更新：已于北京时间 **2026-11-26 12:59:30** 随开发管理全部待发布更改正式上线，配套后端与迁移已完成。下文保留当时预览阶段的验证边界；当前状态见[正式发布记录](all-unpublished-release-20261126.md)。

状态：统一前端预览，未正式部署。

预览入口：<https://oa.hzmaijie.com:4433/__preview/start?app=dev-management>。沿用原登录、生产 API、业务权限及审计；本次没有修改生产数据或部署服务。

## 实现及清理清单

| 范围 | 结果 |
| --- | --- |
| App 外壳 | 最小画布 1024px，窄窗口横向浏览，始终显示桌面侧栏；删除手机菜单、遮罩、开关状态、滚动锁、宽度监听及安全区样式。 |
| 硬件／软件需求 | 统一桌面多选筛选、目录／思维导图／分区及编辑交互；删除双份筛选状态、手机表单、宽度查询及对应监听。目录详情读取补齐修订计数，忽略过期响应。 |
| 项目／排期／任务 | 统一进度多选、逾期分组、负责人／月份分组、完整属性、产品选择、新建任务及模板同步；删除手机简化卡片、分组、属性 schema 和宽度切换逻辑。 |
| 资料管理 | 所有宽度显示生产／开发资料、文件管理及产品树维护；合作设备／合作家具隐藏规则全尺寸生效。URL 指向同一产品时保留已保存的主干、停用筛选和画布选择，其他产品不复用旧选择。 |
| 设置／人员／统计／日志 | 使用完整桌面入口、筛选和维护能力；通用设置目录树保持带表头和排序手柄的桌面表格，通过容器横向滚动访问全部列。 |
| 主干权限 | 统一进入权限分配页；旧 `settings/main-permissions/` 地址归一到 `settings/permissions/?item=main-permissions`，保留历史、刷新和离开保护。 |
| 弹窗／抽屉／预览 | 桌面结构和宽度；遮罩可双向滚动、面板不压缩，安全居中保证左侧可达；提交、上传及未保存保护继续生效。 |
| 留言 | 统一桌面输入、浮层移动及删除确认弹窗，移除手机输入框和内联删除确认。 |
| 共用组件 | `html[data-platform-layout="desktop"]` 显式控制侧栏、详情抽屉、建议、任务 iframe、图片／视频附件，覆盖传送到 body 的内容，App 卸载恢复原标记。默认模式保持原行为。 |
| 优化建议内嵌任务 | iframe 最小宽度 1024px，宿主提供横向滚动；独立打开外部 App 沿用自身布局。 |
| 无调用方代码 | 清理手机菜单导出、旧生命周期单选筛选及匹配函数、旧思维导图裁剪辅助函数、无用导入、局部表单计算和废弃测试断言。 |
| 离线源码 | 仅移除失效菜单按钮、CSS 及 `offlineToggleMobileMenu` 构建注入引用；未重新生成已交付 HTML、样本和清单。 |

保留正常桌面空间换行、菜单按真实视口定位、画布缩放／平移、原生滚动、键盘操作、精确指针判断、减少动画和高对比度偏好。钉钉外链的操作系统判断用于原生导航，保留。剩余 1050／1080／1120／1279px 样式只调整桌面字段列数、间距和换行，不隐藏业务功能。

核对了页面及前后端调用链：本次删除的是界面分支，没有移动界面独占且仍需删除的公共 API、服务或数据模型。业务接口、授权和历史数据复用；没有为布局改造新增 API 或迁移。工作树原有资料夹等功能及其他 App 修改保留，独立于本次布局变更。

## 验证结果与证据

证据统一位于仓库根目录 `.codex-artifacts/dev-management-desktop/`，验证构建也输出到该目录，不替换生产资源。

- 统一预览实际源站 `http://127.0.0.1:22001`：1440×960、1024×768、768×1024、390×844 共 52 次页面访问；覆盖硬件需求、软件需求、排期、项目、任务、资料、统计、人员、模板、权限、日志、通用设置和建议。检查桌面标记、侧栏、1024px 画布、横向浏览、旧权限 URL、窗口缩放保留草稿、弹窗双向滚动及取消／放弃离开。`browser-complete.log`、`browser-verification.json`，没有未处理接口、页面异常或 Vue 警告，生产 API 写入为 0。
- 权限与模板相关浏览器回归 51/51：权限修订冲突、身份、草稿离开和模板同步，见 `permissions-template-final.log`。
- 资料与产品树维护回归 17/17：隔离后端中的整夹／空目录上传、重名处理、取消／重试、预览、ZIP 下载、复制／移动／删除、修订和权限拒绝、草稿／上传离开保护；含 390px 文件管理和右键菜单边界，见 `materials-final.log`。
- 项目属性与详情、关联需求跳转、任务创建／完成／回退、节点推进条件及版本核验分别通过相应用例，任务相关最终独立回归 26/26，见 `tasks-complete.log`。证据为 `groups-detail-final.log`、`flows-layout-final.log`、`flows-final.log`、`core-regression-final.log`；这些扩展组合日志同时保留早期旧手机断言失败，不能将整个组合日志标记为全绿。
- 项目月份和逾期分组 20 个子项、版本默认主干及生命周期 27 个子项、人员 2 项通过，见 `core-complete.log`。排期和自定义树排序更新旧手机断言后的完整复跑 67/67，见 `schedule-tree-final.log`。
- 项目创建 44 个子项中，首次并行运行有 2 个候选缩略图尺寸等待超时；保持实现与断言独立复跑两个失败项均通过，见 `archive-create-complete.log`、`conversion-retry.log`。未将并行运行日志标记为全绿。
- 通用设置完整维护、表头、列对齐、手柄、横向和纵向滚动及无权限检查通过，见 `settings-final.log`；软件产品档案关联及分区回归 11/11，见 `software-archive-final.log`；右键用例先等待横向滚动事件结束，避免测试的自动滚动关闭刚打开的菜单。
- 共用组件 desktop 标记、默认模式和恢复验证 3/3，模板默认响应式验证 10/10，见 `shared-marker.log`、`shared-default.log`。平台、CRM、after-sales／competitive／feedback／help／product-archive 等代表性遮罩回归 27/27，见 `shared-backdrop-complete.log`。建议列表及转任务通过，见 `shared-suggestions-default.log`。
- 最终全量前端单元测试 834 项、827 通过、7 失败，见 `unit-final-verified.log`。与修改前 833 项、826 通过、7 失败的失败集合相同；删除无调用方辅助函数的废弃测试并增加桌面策略等用例后，数量发生变化。没有新增单测失败。
- 在线 Vite 验证构建、离线兼容构建、源码符号和差异检查见 `build-complete.log`、`offline-complete.log`、`diff-check.log`、`layout-scan-final.txt`。离线兼容输出到 `offline-compat/`，不写正式 exports。

截图（均在证据目录）：

| 尺寸 | 权限页 | 编辑及离开保护 |
| --- | --- | --- |
| 1440×960 | `desktop-1440-permissions.png` | `desktop-1440-draft.png` |
| 1024×768 | `desktop-1024-permissions.png` | `desktop-1024-draft.png` |
| 768×1024 | `desktop-768-permissions.png` | `desktop-768-draft.png` |
| 390×844 | `desktop-390-permissions.png` | `desktop-390-draft.png` |

通用设置带数据的宽／窄窗口截图为 `settings-1440.png`、`settings-390.png`。窄窗口截图仅显示当前横向位置，完整内容通过滚动访问；已检查左右两端可达，不能以单张截图显示全部桌面内容为验收标准。

已交付离线文件 SHA-256 保持不变，见 `offline-compat-verification.json`：

- `开发管理-离线演示.html`：`8fab5e482b909b8c3d2e260939a773457803dcab46e708e89935bd54817f899f`。
- `build-manifest.json`：`6f9b6e47d54507ac09661285ea3361fce8d76b599b558597ec6fff104b8a0533`。

## 既有失败、限制和后续

- 全量单测的 7 项既有失败：三个 API 测试加载器追加重复 `.js`、一个进度居中源码断言、两个优先级 CSS 源码断言、一个“软件缺陷修复”术语误报，继续按 `DM-TEST-20261125-01` 跟踪。
- 共用建议关联任务套件的 3 个子项失败：两项任务处理调用数为 0，一项等待“登记处理”入口超时。使用修改前的六个共用组件复测结果相同，见 `shared-task-baseline.log`；不视为本次改造已通过的真实任务操作验收。
- 商城代表性遮罩脚本中 Dialog／Drawer／MessageBox／Workbench 通过，Roles 等待“添加”入口超时；修改前共用组件的对照运行见 `mall-backdrop-baseline.log`。全平台静态遮罩检查发现 expense 两处和 prototype 一处既有绑定问题，未修改这些 App。
- 浏览器写入使用合成接口响应或隔离后端，未在生产上修改权限、项目、任务或附件。52 次页面遍历包含空状态，具体业务写入以专项套件的覆盖为准，不代表所有页面的全部数据组合均已验证。
- 使用桌面 Chromium 验证四种视口；未进行实体 iOS／Android、Safari、Edge 的独立设备验收。浏览器／系统对横向滚动条的显示方式不同，窄窗口须横向浏览桌面画布。
- 本次实现完成，不新增业务技术债务或临时保存方案。测试加载器、旧源码断言、既有建议任务和商城脚本问题优先级为 P2；不绕过权限或替换其他 App 的实现解决测试。
- 正式部署尚未执行。后续按统一预览确认和正式发布规范进行生产配置预检、隔离构建、必要备份、部署及上线验证；本次不执行生产迁移。

## 复现

```bash
DEV_MANAGEMENT_DESKTOP_PREVIEW=http://127.0.0.1:22001 node --test apps/dev-management/frontend/tests/desktop-layout.browser.test.mjs
node --test apps/dev-management/frontend/tests/desktop-shared.browser.test.mjs
node --test apps/dev-management/frontend/tests/schedule-product-groups.browser.test.mjs apps/dev-management/frontend/tests/custom-product-workspace-order.browser.test.mjs
node --test apps/dev-management/frontend/tests/general-settings-trees.browser.test.mjs apps/dev-management/frontend/tests/software-product-archive.browser.test.mjs
npm --prefix apps/dev-management/frontend test
npm --prefix apps/dev-management/frontend run build -- --outDir /usr/local/mj_program_platform/.codex-artifacts/dev-management-desktop/build --emptyOutDir
node .codex-artifacts/dev-management-desktop/offline-compat.mjs
git diff --check -- apps/dev-management packages/platform-ui
```

上述构建仅做验证，不作为生产发布产物；正式生产前端构建必须显式使用 `server.env.docker` 和标准发布入口。
