# 登记预采购批量填写需求日期

2026-11-18：桌面“登记预采购”的物料勾选工具栏新增“批量需求日期”和“应用到已选物料”。先勾选、填写日期，再应用；仅更新当前勾选且符合原登记条件的物料草稿。应用后可逐行调整，最终点击“登记预采购”保存。

## 范围与状态

- 不自动勾选物料，未勾选行、已制单锁定行及其他不可登记行不受影响；全选继续复用原有可登记范围。
- 未选物料或未填日期时不能应用，并提供具体原因；没有可登记物料时日期框也禁用并提供原因。
- 应用沿用原行级需求日期字段及校验、未保存保护、失败留稿、重试和审计请求，不引入新 API 或批量业务提交。
- 日期输入本身不修改各行，点击应用会覆盖所选行原需求日期；应用提示明确仍可调整、尚待登记。提交中继承原 fieldset 禁用保护；重新打开表单清空批量日期。
- 仅增加桌面控件，手机保留原逐行日期、登记字段和入口；没有后端、数据库或权限变更。

## 验证

- 新增可重复运行的 `frontend/tests/prepurchase-batch-date.browser.test.mjs`，4 项通过：1440×900、1024×768 的选中范围、锁定保护、键盘应用、逐行调整、未保存保护、失败重试、提交中禁用及重新打开；全部锁定；390×844 手机原布局及留稿。
- 浏览器使用真实 Vue 表单、校验及备料提交逻辑，BOM 接口和命令服务为隔离模拟；验证实际提交的两行及各自日期、重试请求一致，没有访问或修改生产业务。此次未重新执行真实后端／数据库全链路。
- 全部 377 项前端单元测试通过。检查发现新禁用日期框缺少原因提示，补齐后单元及浏览器回归均通过。
- 显式 `server.env.docker` 的统一前端隔离构建通过。保留既有大分块提示，没有新增配置或 Secret 写入前端。
- 统一预览服务健康，实际 Vite 编译组件已包含新增控件；[统一前端预览](https://oa.hzmaijie.com:4433/__preview/start?app=procurement-management)仍连接生产 API，尚未正式发布。

复测命令：

```bash
cd apps/procurement-management/frontend
CHROMIUM_PATH=/home/h3c/.cache/ms-playwright/chromium-1228/chrome-linux64/chrome node --test tests/prepurchase-batch-date.browser.test.mjs
npm test
```

截图：[1440 桌面](evidence/prepurchase-batch-date/desktop-1440.png)、[1024 桌面](evidence/prepurchase-batch-date/desktop-1024.png)、[390 手机](evidence/prepurchase-batch-date/mobile-390.png)。测试日志位于同一证据目录。

构建源码、产物及日志位于 `backups/apps/procurement-management/prepurchase-batch-date-20261118-011137/`。写入前已确认新盘 `/dev/sda`、XFS、UUID `b6a8a116-d267-4755-b300-758729d7750b`。

无新增技术债务或临时业务妥协；现有 API 接收相同的逐行日期。待完成 P1：用户确认预览后统一正式发布及上线核验；其余既有债务保留。
