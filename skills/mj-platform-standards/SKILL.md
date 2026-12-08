---
name: mj-platform-standards
description: 迈杰平台全平台开发规范。用于 mj_program_platform 内新增、修改或评审独立应用、应用模板、脚手架、权限页、表格选框、表单、抽屉、平台登录集成及共享界面；统一既有工作台风格，并保留明确的业务权限和终端差异。
---

# 迈杰平台开发规范

以本仓库 `apps/starter-app` 为可运行样本，以 `packages/platform-ui` 为共享界面实现。不能把任意一个旧应用整体当作规范，也不能把尚未裁定的差异升级成全平台规则。

## 开始工作

1. 定位仓库根目录，阅读目标 App 的 `AGENTS.md`、README 和当前工作树差异；保留用户已有修改。以下仓库路径均相对仓库根目录。
2. 按任务读取下表对应参考。新建 App 必须读视觉、交互、权限、工程四项；局部改动只读相关项。说明采用的规范及业务例外，不必让用户重复确认正常实现步骤。
3. 先查共享组件、模板和真实调用链，再改目标文件。存在 `.codegraph/` 时遵守仓库 CodeGraph 指令；不存在则使用 `rg`，不自行建立索引。
4. 先复用，再扩展；需要新通用行为时更新模板，确保脚手架能够继承。已有系统的专项权限不得被模板的单一管理员示例覆盖。
5. 按 [验证规范](references/verification.md) 验证实际改动，交付具体结果、证据和未验证边界。

| 工作内容 | 必读参考 |
| --- | --- |
| 外壳、布局、色板、字号、按钮、权限页外观、移动端 | [视觉与组件](references/design.md) |
| 表格、单多选、日期附件、抽屉、确认、未保存保护 | [交互与状态](references/interactions.md) |
| 身份、组织、权限分配和服务端授权 | [权限与身份](references/permissions.md) |
| 员工、部门、公司主体、省市区的名称/ID/拼音搜索与快照 | [统一目录搜索](references/directory-search.md) |
| 新 App、脚手架、接口、迁移、构建、交付 | [工程与操作](references/development.md) |
| 修改现有系统或遇到规范冲突 | [系统适用范围与差异](references/app-boundaries.md) |

## 必须保持

- 统一内部工作台风格：白底、slate 灰、蓝色主操作、紧凑表格；共享顶部栏/侧栏/详情抽屉，不重新造外壳。
- 页面修改按终端限定范围：用户未明确要求手机端时，只改桌面端，保持现有手机页面的布局、样式、入口和交互不变。涉及共享组件或响应式样式时须隔离桌面改动并检查手机端回归；无法保证不影响手机端时先向用户说明并取得确认。
- 控件外观和交互一起复用；权限页必须解释授权来源与实际生效人员，服务端独立校验，不能只有漂亮的前端开关。
- 遮罩完整点击、键盘操作、焦点归还、提交中保护和所有离开路径的未保存确认，属于组件契约。
- 常规保存、配置、提交成功通过现有结果和业务状态体现，不新增“已保存”等成功横幅，不撑高页面或抽屉、不挤动内容和滚动位置；用户要求去掉时，不擅自换成 toast 或其他弹出提醒。保留必要的失败提示、校验和操作确认。
- 预览就是真实业务页面：修改的是预览前端，已有真实接口直接接；暂缺的接口等用户部署后就应能正常操作，无需退出预览。不得自行增加模拟保存、模拟审批、模拟发布或独立的内存业务数据。具体边界见[工程与操作](references/development.md#统一预览与正式发布)。
- 不以“统一”为由改业务授权优先级、增加平台超级权限、给桌面专用系统承诺手机支持，或自动部署。
- 本 skill 是规范入口。旧 Markdown 保留接口细节和运维说明；新模板的明确决策见本 skill，未裁定冲突见差异表。用户当前指令始终优先。

## 实现索引

- 详情抽屉外壳：`packages/platform-ui/src/PlatformDetailDrawer.vue`；内容结构基准：`apps/starter-app/frontend/src/components/examples/ExampleDetailDrawer.vue`。
- 视觉参数：`apps/starter-app/frontend/src/platform-tokens.css`；样式：同目录 `styles.css`。
- 权限三段布局：`frontend/src/components/AdminPermissionSettings.vue`。
- 表格与字段：`frontend/src/components/examples/`；未保存弹窗：`frontend/src/components/UnsavedChangesDialog.vue`。
- 目录快照搜索：`packages/platform-ui/src/directory-search.js`；权威端点与字段契约见 [统一目录搜索](references/directory-search.md)。
- 生成器：`platform_runtime/scaffold.py` 的 `_starter_frontend_files` 复制模板全部 `frontend/src`；不要只改不会被采用的备用字符串模板。
- 规范回归：`apps/starter-app/frontend/tests/standards.browser.test.mjs`、`platform_runtime/tests/test_scaffold.py`。
