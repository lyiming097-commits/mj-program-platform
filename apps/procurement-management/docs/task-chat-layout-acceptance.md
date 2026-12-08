# 任务节点聊天区布局验收

验收日期：2026-11-04。

## 修改范围

仅调整桌面任务执行详情中的备料、装配节点聊天区，列表分栏和详情抽屉共用。手机端继续使用原有详情及记录表单。

- 标题与催办入口放在同一行，空间不足时自然换行；保留真实催办数量、入口及权限。
- 消息按经办人和时间、正文、附件排列。时间使用北京时间，精确到分钟，悬停可查看完整原始时间；正文保留换行，长文本与文件名允许换行。
- 去除聊天内部嵌套卡片和附件工具栏边框。输入框下方左侧为选择附件，右侧为发送；已选文件显示名称和数量。
- 继续复用节点记录及附件 API，保持显式发送、提交中禁用、附件部分失败重试、下载及草稿离开保护。

1440×900、默认 55% 详情分栏下，空聊天区高度从约 289px 降至 186px，输入区域从 208px 降至 109px。聊天记录按内容自然增高，未增加独立的纵向滚动容器。

## 验证

前端构建通过：

```bash
npm --prefix apps/procurement-management/frontend run build
```

构建仍有 Vite 大包体积提示，本轮未调整分包。

已有真实 API 浏览器回归通过，共 2 项：

```bash
PROCUREMENT_TEST_PYTHON="$PWD/.local/venvs/procurement-management/bin/python" \
node --test --test-name-pattern '库存与成品缺口|草稿离开' \
apps/procurement-management/frontend/tests/task-detail-autosave.integration.test.mjs
```

专项浏览器检查使用隔离的 Django SQLite、附件目录和 Chromium，覆盖：

- 1440×900、1024×768：附件和发送同排，聊天区及页面均无横向溢出；列表分栏与详情抽屉正常展示。
- 原生文件选择器、多行消息、多附件、仅附件发送、超长文件名换行、下载及刷新恢复。
- 第二个附件模拟 503 失败后，重试只补传该附件；仅创建一条聊天记录，累计上传请求 3 次。失败期间保留文字和文件并锁定修改。
- 备料、装配聊天均能发送并在刷新后恢复；只读人员的文字、附件和发送控件禁用。
- 已有回归覆盖草稿离开取消、503 原请求重试、409 保留草稿及 390×844 手机端手动保存。专项检查确认手机未出现桌面紧凑聊天表单且无页面横向溢出。

验收未写入开发业务库；临时数据库、附件和测试服务随检查结束清理。

## 截图

- [备料空状态 1440](evidence/task-chat-layout/purchase-empty-1440.png)
- [备料空状态 1024](evidence/task-chat-layout/purchase-empty-1024.png)
- [多附件草稿与长文件名](evidence/task-chat-layout/purchase-draft-1440.png)
- [发送后的消息及附件](evidence/task-chat-layout/purchase-sent-1440.png)
- [装配聊天](evidence/task-chat-layout/assembly-1440.png)
- [详情抽屉](evidence/task-chat-layout/drawer-1440.png)
- [手机端回归](evidence/task-chat-layout/mobile-390.png)

## 流程动态独立卡片

桌面备料、装配节点的流程动态已移出节点内容卡片，与其并列放在详情滚动正文中。复用原有白底、灰边和 8px 圆角，卡片之间保留 4px 间距，首次打开及刷新后默认展开，仍可点击标题或使用 Enter、空格折叠和展开。动态内容及来源不变。

前端构建和隔离真实 API 浏览器专项检查通过：备料列表分栏 1440×900、1024×768，装配列表分栏 1440×900，以及详情抽屉 1440×900。确认独立卡片、默认展开、键盘折叠、刷新恢复及无横向溢出；390×844 手机继续使用旧详情，浏览器无运行错误，临时数据随环境关闭清理。

- [备料分栏](evidence/task-activity-card/purchase-1440.png)
- [1024 宽度](evidence/task-activity-card/purchase-1024.png)
- [装配分栏](evidence/task-activity-card/assembly-1440.png)
- [详情抽屉](evidence/task-activity-card/purchase-drawer.png)
- [手机回归](evidence/task-activity-card/mobile-390.png)
