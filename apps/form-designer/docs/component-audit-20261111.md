# 15 类基础组件实测（2026-11-11）

后续状态：下述 3 个设计器预览问题已修复，10 项浏览器回归通过，并与手机审批入口一起正式发布。详见 [组件预览修复记录](component-preview-fixes-20261111.md) 和 [正式发布记录](mobile-components-release-20261111.md)。本报告保留修复前的正式版实测结果。

结论：15 类组件均可添加到表单、保存和重新打开。正式申请页的桌面（1440px）和手机（390px）填写、草稿恢复、提交及详情读取通过；图片和附件的真实上传、持久化及下载通过。设计器内的“预览”有 3 个可复现问题，不能认定所有入口均可用。本次仅测试和记录，未修改或发布业务代码。

## 逐项结果

| 组件 | 正式申请页实测 | 设计预览问题 |
| --- | --- | --- |
| 单行文本 | 输入、草稿恢复、提交后原值保存 | 本轮未发现 |
| 多行文本 | 中文和换行完整保存 | 本轮未发现 |
| 数值 | `123.45` 填写、恢复和提交通过 | 设为必填后提交报 `TypeError: trim is not a function` |
| 评分 | 数字方式输入 `4`，恢复和提交通过 | 只有星形图标，没有可操作的评分控件 |
| 单选 | 选择和保存选项二 | 本轮未发现 |
| 复选 | 选项一、三以数组保存 | 本轮未发现 |
| 下拉单选 | 选择和保存选项二 | 本轮未发现 |
| 下拉复选 | 多项选择以数组保存 | 本轮未发现 |
| 成员 | 桌面按部门选择、清除、拼音搜索；手机选择；保存稳定人员 ID | 本轮未发现 |
| 部门 | 当前实现是文本输入，“测试部”保存通过；不具有组织部门选择功能 | 功能边界，未把文本框认定为部门选择器 |
| 日期 | `2026-11-11` 填写和保存通过 | 本轮未发现 |
| 日期区间 | 起止日期填写、恢复，以两个日期的数组保存 | 日期输入未绑定答案，填写后提交载荷仍为 `""` |
| 图片上传 | PNG 真实上传、缩略图、新窗口预览、下载、草稿恢复、提交后详情读取通过 | 未发布表单的本机预览分支未做本轮完整链路检查 |
| 附件 | 中文 TXT 多文件上传、移除、拖拽、下载、草稿恢复、提交后详情读取通过 | 同上 |
| 说明文字 | 固定说明正确显示 | 本轮未发现 |

“本轮未发现”不代表逐一覆盖设计预览的所有属性组合。所有 15 类均覆盖添加、保存、重新编辑及正式填写；预览专项用例检查了评分、日期区间和必填数值。

## 问题复现及定位

1. 编辑任一含“评分”的表单 → 预览：星形仅作为 SVG 展示，无法点击选择。`frontend/src/Designer.vue` 的 `field.type === 'rating'` 分支只渲染 `Star`。
2. 编辑含“日期区间”的表单 → 预览 → 填写开始及结束日期 → 提交：请求中的 `values.dateRange` 仍为空字符串；日期输入未绑定 `previewAnswers`。
3. 将“数值”设为必填 → 预览 → 输入 `123.45` → 提交：Vue 将数值输入转换为数字，而 `answerHasValue` 调用字符串 `trim()`，导致提交未发出请求。浏览器控制台已采集实际错误。

问题均在已发布 JS `index-DOvp1qbC.js` 复现。回归用例保留真实失败状态，未通过跳过或降低断言掩盖问题。

## 文件与权限检查

- 浏览器实际上传 PNG 和中文 TXT，检查下载文件名及完整字节一致；保存草稿后刷新，再提交申请并打开详情，文件均继续可读，详情不提供移除入口。
- 验证多附件、移除、拖拽上传；空文件、单文件超过 20 MB、一次超过 10 个文件被阻止；伪装为 PNG 的文本由真实服务端拒绝。
- 生产后端镜像中的 29 项上传／申请预览测试通过，其中 15 项为上传专项，覆盖字段与用户权限、其他用户越权读取、隐藏／只读字段、无效图片、文件大小、必填、审批人和执行人上传、撤回后重用文件、中文文件名与字节持久化。
- 本轮浏览器正向图片用 PNG、附件用 TXT；没有逐一测试 JPEG/GIF/WebP 和每一种 Office 文件。未连接实际钉钉客户端。

## 环境和证据

前端加载正式网址静态资源；浏览器仅将 API 请求转给本机隔离测试服务。测试服务运行正式后端镜像，使用临时 PostgreSQL；只替换身份与组织目录，表单保存、上传、审批提交和数据库持久化均走真实实现。未创建生产测试审批、未使用真实账号或修改生产权限。

- 审批前端镜像：`72e35477a5fb89fcded4ab7de013a2364bd986b6516b51c7d41a4f5b4437fb7e`。
- 审批后端镜像：`ee7accb64c7e676431749969ed46c66eee6153e7c51b54b9cdb2f7b6932c93e8`。
- 浏览器：7 个综合用例，4 个通过、3 个失败（上述真实预览问题）。
- 日志：`.codex-artifacts/approval-components-20261111/backend.log`、`public-verified.log`。
- 证据：`persisted-1440.json`、`persisted-390.json`、`design-preview-date-range-payload.json`、`design-preview-required-number.json`；截图 `all-components-1440.png`、`all-components-390.png`、`design-preview-rating.png`。
- 可重复测试：`frontend/tests/components.browser.test.mjs`、`frontend/tests/support/components-api.py`。测试后清理本次隔离服务和临时测试数据库，保留上述报告与证据。

## 重跑方式

仅使用 `backend/test-postgres.compose.yaml` 的隔离 PostgreSQL（独立 Compose 项目、测试凭据、tmpfs），禁止连接生产网络或挂载生产环境文件。

在此测试网络内，以待验证后端镜像运行 `components-api.py`，挂载为 `/fixture.py` 并使用 `python /fixture.py` 启动。环境要求 `DB_HOST=postgres`、`DB_NAME=form_designer_check`、`DB_USER=form_designer_check`、`DB_PASSWORD=isolated-test-only`，设置独立的 `DJANGO_SECRET_KEY`；仅将 8080 端口映射到宿主 `127.0.0.1` 随机端口。脚本对数据库名称和主机有启动断言。

```bash
MJ_COMPONENT_API=http://127.0.0.1:<测试端口> \
MJ_APPROVAL_PUBLIC_ORIGIN=https://oa.hzmaijie.com:4433 \
node --test apps/form-designer/frontend/tests/components.browser.test.mjs
```

省略 `MJ_APPROVAL_PUBLIC_ORIGIN` 时使用本机 Vite 源码页面。所有业务 API 仍代理到指定的隔离测试服务。本报告所测正式版本复现了 3 个预览失败；后续修复将回归扩展为 10 个用例，当前源码已全部通过。重跑时设置 `MJ_COMPONENT_ARTIFACTS` 指向新的证据目录，避免覆盖本次审计结果。
