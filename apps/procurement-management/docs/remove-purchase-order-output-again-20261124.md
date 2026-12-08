# 再次移除采购单打印和 PDF 导出

> 发布状态：已于 2026-11-24 15:46:19（北京时间）随 `all-pending-20261124-073200` 配套正式发布。以下预览／待发布表述为开发当时的历史记录，以[本次正式发布记录](deployment-all-pending-20261124-073200.md)为准。

2026-11-24，开发及统一前端预览完成，尚未正式发布。

## 原因与历史记录更正

首次删除已进入 `all-pending-20261123-090336`、`all-pending-20261123-142401`。后来恢复生产执行时，原退役清单误包含同期采购输出删除和浏览器断言，逆向恢复又覆盖了这两个无关文件。

`backups/apps/procurement-management/restore-production-20261123-153111/apply-manifest.json` 明确记录：

- `PurchaseDetailDrawer.vue` 从 `fc3ee241…` 恢复为旧文件 `8109b85a…`，移除了委外类型限制并重新显示普通采购输出按钮。
- `purchase-detail-dialog.browser.test.mjs` 从 `19fb6583…` 恢复为 `f0d67046…`，同时删除了检查“打印采购单”“导出采购单 PDF”不存在的四条断言。

重新引入的代码随 `all-pending-20261123-155448` 发布，当前正式版本 `all-pending-20261124-040518` 继续携带。已核对运行前端 `PurchaseDetailDrawer-qm907BUd.js` 与最新冻结构建资源 SHA-256 相同。`restore-production-execution-20261123.md` 和 `deployment-all-pending-20261123-155448.md` 中“保留输出移除”的表述不准确，应以本记录及实际清单为准。

## 本次改动及调用边界

- 普通采购底栏保留关闭、编辑采购单和采购合同办理，移除打印、PDF 导出入口。
- 将通用 `documentAction` 改为委外单专用 `outsourceDocumentAction`；入口使用委外类型判断，函数再次验证类型，普通采购不能继续调用输出。
- `order-document.js` 仍由委外单桌面打印、PDF 导出实际调用，保留其共用数据转换和分页渲染。合同继续使用现有合同输出，不删除真实共用实现。
- 已核对前后端调用：这两个按钮由浏览器生成打印页和 PDF，无专用后端 API；单据读取、编辑接口继续使用，不改模型、迁移、数据或镜像。
- 保留工作树其他修改，本次不维护手机端、不执行正式发布。

## 验证

- 采购详情 7 项浏览器检查通过：768／1024／1440px 按钮缺席、表内滚动、固定头尾、来源订单及整单查看、合同入口、关闭焦点、撤销失败留稿。既有两个委外混合合同旧夹具不属于本次场景，未运行，不计为通过。
- 单据入口及委外长来源跨页打印／PDF 8 项浏览器检查通过。
- 单据与合同字段边界、备注及来源数量 9 项单元检查通过。
- 负向验证只将组件换回移除前源码，保持相同新断言；1440px 场景在“打印采购单”实际数量 `1`、预期 `0` 处失败，确认断言能够拦住本次回归。
- 标准隔离构建显式指定 `server.env.docker`，成功，保留已有大 chunk 提示。
- 统一预览健康且已编译委外专用处理及标签，沿用正式登录、岗位权限和 API；没有提交生产业务写入。未进行真实账号完整办理验收。

首轮浏览器启动因夹具默认 `/usr/bin/chromium` 不存在而失败，原日志保留；停止该轮测试进程，显式指定已安装 Chromium 路径后完成上述检查，没有修改断言或将启动失败计为业务失败／通过。

证据、修改前文件、隔离源码、负向源码、截图和构建日志：`backups/apps/procurement-management/remove-order-output-again-20261124-045202/`。写入前已确认 `/dev/sda`、XFS、UUID `b6a8a116-d267-4755-b300-758729d7750b`。代表截图：`evidence/purchase-detail-1024.png`。

构建命令：

```bash
python3 scripts/frontend-release.py build --app procurement-management --env-file server.env.docker --source-root backups/apps/procurement-management/remove-order-output-again-20261124-045202/source --out-dir backups/apps/procurement-management/remove-order-output-again-20261124-045202/dist
```

## 后续发布核验

恢复历史功能应按目标业务的实际补丁处理，不能将时间窗口内其他功能的变化一起逆向覆盖。今后发布采购 App 时，应执行以下按钮回归并对照最终构建页面检查；只验证资源摘要、生产流程或单元测试不足以证明该入口仍已删除。

```bash
CHROMIUM_PATH=/home/h3c/.cache/ms-playwright/chromium-1228/chrome-linux64/chrome node --test --test-name-pattern='采购详情|审批与下单|路由卸载|采购单独立|嵌套撤销' tests/purchase-detail-dialog.browser.test.mjs
```

以上从目标前端目录执行，其他环境使用其真实 Chromium 路径。

[统一前端预览](https://oa.hzmaijie.com:4433/__preview/start?app=procurement-management)。用户确认后再按既有流程正式发布采购 App 全部待发布更改。本次无新增技术债务或临时业务妥协；尚待预览确认及正式发布。
