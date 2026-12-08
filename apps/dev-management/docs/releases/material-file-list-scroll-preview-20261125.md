# 开发资料文件列表滚动修复（2026-11-25）

状态：修复预览已确认，已于北京时间 2026-11-25 23:26:10 正式发布。详见 [正式发布记录](material-file-list-scroll-release-20261125.md)。以下保留修复阶段的验证范围。

预览入口：<https://oa.hzmaijie.com:4433/__preview/start?app=dev-management>。沿用正常登录、业务权限及生产 API。

## 问题及修复

开发资料文件较多时，纵向 flex 工作区的默认 `min-height: auto` 随内容撑高，外层资料面板的 `overflow: hidden` 裁掉下方内容。165 条文件复现时，文件列表的可见高度和内容高度均为 7297px，滚轮无法改变其 `scrollTop`。

仅在桌面断点（宽度至少 768px）为 `.materials-workspace` 与 `.materials-list-surface` 设置 `min-height: 0`，让工作区遵循面板高度，让文件列表按工具栏及上传记录以外的剩余空间滚动。列表也不再受原 300px 最小高度挤压，上传记录和操作按钮可保持可见。不改变手机样式、接口、数据及权限。

## 验证

回归文件：`frontend/tests/development-materials.browser.test.mjs`。使用真实 App 外壳、VersionsBoard 和工作区组件，拦截业务 API，以 165 条合成文件和 12 条模拟上传失败记录验证布局；没有写入生产数据。

- 修改前，两种桌面尺寸新增的滚动用例均失败，复现列表超出可见工作区。
- 修改后，全部 7 个浏览器子用例通过（Node 含父测试统计为 8/8）。
- 文件列表滚轮向下、向上及末条完整可达；工具栏固定可见，外层页面无纵向或横向溢出。
- 上传记录出现后，列表及队列可独立上下滚动；清除记录后恢复列表空间。
- 1440×960 与 1024×768 双向调整窗口大小后仍正常。
- 原生产资料四类主干、页签地址历史／刷新、浏览器返回草稿保护及 390×844 手机入口回归通过。

真实 App 测试中的列表高度及滚轮位置如下（像素）：

| 视口 | 仅文件列表高度 | 显示上传记录后列表高度 | 下滚／上滚后的 scrollTop |
| --- | ---: | ---: | ---: |
| 1440×960 | 706 | 420 | 600／200 |
| 1024×768 | 493 | 210 | 600／200 |

另通过统一预览正在运行的 Vite 源站 `http://127.0.0.1:22000` 检查实际 App，使用独立浏览器上下文拦截所有业务 API。两种桌面视口的 165 文件列表上下滚动、末条可达及资源加载通过，生产写入为 0。直接访问本机源站时，公开预览专用的 HMR WebSocket 地址产生每上下文 1 条连接错误，已单独记录；此检查未把该连接错误作为业务错误，也未替代公网入口的正常登录校验。

前端 Vite 验证构建通过，产物仅保存在证据目录，没有替换生产资源。`git diff --check -- apps/dev-management` 通过。本次为桌面 CSS 修复，未更改后端，未再次执行全量后端与全量前端单测。

## 证据及复现命令

仓库根目录执行：

```bash
node --test apps/dev-management/frontend/tests/development-materials.browser.test.mjs
npm --prefix apps/dev-management/frontend run build -- --outDir /usr/local/mj_program_platform/.codex-artifacts/dev-materials-scroll-diagnosis-20261125/build
git diff --check -- apps/dev-management
```

证据位于仓库根目录：

- `.codex-artifacts/dev-materials-scroll-diagnosis-20261125/`：修复前后测试日志、构建日志、源站浏览器脚本及量测、诊断与预览截图。
- `.codex-artifacts/development-materials/file-list-scroll-{1440,1024}.json`：各阶段可见边界、滚动位置及页面溢出量测。
- `.codex-artifacts/development-materials/file-list-scroll-{1440,1024}-{files,queue,resized,cleared}.png`：各阶段截图。

## 交付范围

本次功能及相关验证已完成，后续正式发布及公网验证见上方发布记录。未新增技术债务或采用临时业务方案。已知全量前端测试问题仍按 `TECHNICAL_DEBT.md` 中 `DM-TEST-20261125-01` 跟踪，不属于本次滚动修复范围。
