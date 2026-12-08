# 设计器预览组件修复（2026-11-11）

后续状态：用户确认“发布吧”后，本次修复已与手机审批入口一起正式发布，详见 [发布记录](mobile-components-release-20261111.md)。以下保留修复时的预览验收过程与证据。

用户要求修复组件实测发现的问题。本次修复位于 `frontend/src/Designer.vue`，已在统一前端预览生效，尚未正式发布；生产前后端、数据库和权限均未变更，无数据库迁移。

## 修复结果

- 评分由装饰性星形改为可选择的原生单选控件，支持鼠标、键盘方向键和清除；保留默认值及自定义评分上限。
- 日期区间的起止输入绑定实际答案，默认值正确回填，提交按两个日期的数组保存；必填缺失、只填一端及结束早于开始均显示字段提示。
- 必填校验正确处理数值，`0`、正负数及小数不再调用字符串 `trim()`；错误提示关联字段并定位首个错误，修改后清除对应提示。

## 验证

`frontend/tests/components.browser.test.mjs` 的 10 项综合回归全部通过，无失败或跳过。浏览器连接隔离 API 和临时 PostgreSQL，使用正式后端镜像；只替换测试身份及组织目录，表单保存、上传、审批提交和数据库持久化均走真实实现。

- 15 类组件的添加、保存、重新编辑，以及 1440px／390px 填写、草稿恢复、真实提交和详情读取通过。
- 评分在 1440px、1024px、390px 下的选择、键盘操作、清除及提交通过；评分默认值及自定义上限通过。
- 日期默认值、真实提交持久化、缺失／单边／倒置边界通过。
- 必填数值的空值提示、`0`、`123.45`、`-2.5`、返回编辑保留值及真实提交通过。
- PNG 图片、中文 TXT 附件的上传、预览／下载、草稿恢复、详情读取、多文件、移除和拖拽回归通过；空文件、超量、超大小及伪图片被拒绝。
- `npm --prefix apps/form-designer/frontend run build` 通过 TypeScript 检查和 Vite 构建。仅有既有的大于 500 KB 分块提示。

本轮未连接实际钉钉客户端，未逐一测试所有图片编码或 Office 文件格式。浏览器测试未创建生产申请或修改生产权限。隔离 API 容器、测试 PostgreSQL 及测试网络已清理。

## 预览与证据

入口：https://oa.hzmaijie.com:4433/__preview/start?app=portal

路径：内部管理 → 审批中心 → 管理审批表单 → 编辑 → 预览。正常预览继续使用平台真实登录、生产 API 和业务权限。

统一预览健康检查通过，正在提供的 `Designer.vue` 已确认含评分、日期区间和数值校验修复。构建产物为 `index-D43PTTeF.js`、`index-C7CEvPNf.css`，未部署到正式前端。

证据目录：`.codex-artifacts/approval-component-fixes-20261111/`。

- `components.log`：10／10 浏览器回归。
- `build.log`：类型检查与构建。
- `design-preview-rating-1440.png`、`design-preview-rating-1024.png`、`design-preview-rating-390.png`：评分截图。
- `design-preview-date-range-payload.json`、`design-preview-required-number.json`：提交载荷及数值检查。
- `persisted-1440.json`、`persisted-390.json`：15 类组件真实持久化结果。
- `fixture-server.log`：隔离 API 日志；`unified-preview-module.js`：统一预览提供的修复模块。

修复前审计及证据继续保留于 [原报告](component-audit-20261111.md) 和 `.codex-artifacts/approval-components-20261111/`。
