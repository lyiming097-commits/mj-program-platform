# 采购任务工作区滚动修复

日期：2026-11-05。

## 原因与修复

768–1200px 桌面宽度打开任务详情时，分栏使用自适应高度且禁止收缩；列表单独设置 `56vh` 高度，详情另设视口高度和 `440px` 最小高度。1024×768 下，卡片正文可用高度为 602px，内部内容被撑至 1165px，出现外层工作区滚动。

`task-list-layout.css` 中的窄桌面分栏现在填满卡片剩余高度，列表与详情按 2:3 分配空间并允许收缩；实际内容继续在列表表格和详情正文内部滚动。保留窄桌面的上下排列、宽桌面的左右分栏和手机既有布局。

已接收长单还存在独立的问题：详情正文没有自身的定位边界，内部定位元素的溢出计入外层 Grid。30 个产品及 12 条节点记录在 2048×1118 下使卡片正文的 `scrollHeight` 达到 3379px，实际可用高度只有 952px；门户嵌入和独立页面均能复现。桌面详情正文现在使用 `position: relative` 建立定位边界，长内容的滚动范围保留在正文内，详情面板和外层工作区均不额外滚动。

## 验证

- 新增 `task-workspace-scroll.integration.test.mjs`：修复前稳定失败，修复后通过。使用隔离数据库的 30 行真实任务，检查 1024×768、1200×800、768×900、1440×900、2048×1118；覆盖列表和详情独立滚动、到底后外层不滚动、页头及底栏固定、四个共用分栏视图、390×844 手机布局和页面无横向溢出。
- 长单回归创建并审批、接收真实隔离任务，添加 12 条节点记录。覆盖独立页面和带 `data-portal-embed="true"` 的门户 iframe，在 2048×1118、1440×900、1024×768 下检查外层及详情面板无溢出、滚到底后仍不移动固定栏、最后一条记录完整可见，并逐一切换任务接收、备料、装配、检验、入库、出库、辅费登记、发票、付款、归档节点。
- 原有 `task-detail-scroll.integration.test.mjs` 通过，验证鼠标位于横向溢出的产品明细表时，纵向滚轮仍能滚动详情，横向滚轮仍能浏览表格。该回归先使产品表进入视口，兼容产品表后继续显示聊天和节点记录的详情布局。相关回归共 3/3 通过。
- 原始三行任务复现场景在 2048×1118、1440×900、1024×768 均通过；1024×768 修复后卡片正文的 `clientHeight` 和 `scrollHeight` 均为 602px。
- 前端构建通过，保留既有大分包提示。验收数据及附件由隔离测试环境关闭时自动清理，未部署。
- `18081` 开发入口返回的样式与工作树修复文件完全一致。
- 同一份长单的浏览器对照实验中，仅临时移除正文定位规则即可再次复现 952px／3379px 的高度差；恢复规则后 `clientHeight` 与 `scrollHeight` 均为 952px，外层 `scrollTop` 为 0。原始长单场景在独立页面及门户的三种宽屏尺寸下通过。

截图：[1024px 修复前](evidence/task-workspace-scroll/before-1024.png)、[1024px 修复后](evidence/task-workspace-scroll/after-1024.png)、[1440px 修复后](evidence/task-workspace-scroll/after-1440.png)。

长单对照截图：[门户内 2048px 修复前](evidence/task-workspace-scroll/portal-wide-before-2048.png)、[门户内 2048px 修复后](evidence/task-workspace-scroll/portal-wide-after-2048.png)。使用同一隔离任务，截图只保留 App 所在 iframe，修复前已将外层滚动到底以展示多余空白，修复后详情正文滚到底且外层保持原位。

复验命令（仓库根目录）：

```bash
PROCUREMENT_TEST_PYTHON="$PWD/.local/venvs/procurement-management/bin/python" node --test --test-concurrency=1 apps/procurement-management/frontend/tests/task-workspace-scroll.integration.test.mjs apps/procurement-management/frontend/tests/task-detail-scroll.integration.test.mjs
npm --prefix apps/procurement-management/frontend run build
```
