# 默认显示采购流程节点（2026-11-13）

状态：用户确认发布后，已于 2026-11-13 09:32 UTC 与账套修复一起正式发布。正式入口：<https://oa.hzmaijie.com:4433/?app=procurement-management>。预览地址：<https://oa.hzmaijie.com:4433/__preview/start?app=procurement-management>，沿用原登录、预览资格及采购业务权限。

## 行为

原节点栏只渲染工作台接口的 `tabs`。没有启用账套时不会请求该接口，因此整栏为空。

桌面现在复用既有流程定义，默认依次显示：全部执行中、接单审批、待接收、备料中、装配中、检验中、入库中、发货中、辅费登记、发票处理中、付款处理中、待归档、全部已完成。名称及顺序不依赖接口是否返回任务。

- 无启用账套时每类计数为 0，点击更新高亮和 URL，保留原导航及未保存保护，不发工作台查询，不创建任务、账套或默认偏好。
- 有账套时按分类 ID 映射服务器真实计数，服务器数组顺序不影响桌面顺序。加载中、失败或未取得该分类计数时显示“—”，保留加载、错误及重试行为。
- 账套或用户身份改变时立即清除旧列表及统计；失去就绪状态或启用账套后清除旧结果及错误，过期请求不能恢复旧数据。
- 手机继续使用接口分类及原布局，隐藏接单审批分类；手机空账套不新增默认分类。

仅调整采购前端，公共 API、数据库、权限、公司主体及 BOM 授权均未改变。保留前序账套来源修复。当前工作区另有分页底栏改动，保留其源码，不将其纳入本次发布差异。

## 验证

- 前端单测 349 项通过，包括 3 项账套及身份切换、失效清理、迟到响应检查。
- 新增流程节点浏览器验收 7 项通过，覆盖 1440/1024px 桌面、空账套、全部停用、真实 UUID、零及非零计数、加载失败与重试、URL 刷新与历史导航、390px 手机原行为。
- 原账套浏览器回归 9 项通过，包括桌面和手机新增、停用最后一个账套等生命周期。
- 前端构建通过；三种尺寸截图人工核对。模拟请求和写操作全部使用隔离 mock API，未写入生产数据。
- 已将独立前端差异无模糊匹配地叠加到“线上基线＋账套修复”的隔离源码；该源码构建通过，账套和流程节点共 16 项浏览器回归再次全部通过，未带入分页底栏修改。

命令：

```bash
npm --prefix apps/procurement-management/frontend test
npm --prefix apps/procurement-management/frontend run build
CHROMIUM_PATH=/home/h3c/.cache/ms-playwright/chromium-1187/chrome-linux/chrome \
  node --test --test-concurrency=1 apps/procurement-management/frontend/tests/workflow-defaults.browser.test.mjs
CHROMIUM_PATH=/home/h3c/.cache/ms-playwright/chromium-1187/chrome-linux/chrome \
  node --test --test-concurrency=1 apps/procurement-management/frontend/tests/ledger-source.browser.test.mjs
```

源码备份、独立差异、日志、检查记录及截图：`backups/apps/procurement-management/workflow-defaults-20261113-091535/`。写入前已核实为 `/dev/sda` 的 XFS，UUID `b6a8a116-d267-4755-b300-758729d7750b`。

## 正式发布

用户确认统一预览后，使用线上源码基线和前序账套修复叠加本次独立差异，重新构建隔离候选镜像。旧 `ledger-release-20261113-090011` 候选没有本次默认节点修复，已标记被替代，未用于发布。

正式切换前重新核实新盘，保存当前镜像、受影响源码及配置备份；只切换采购前端，其他容器 ID 未变，未包含其他未发布改动。前端镜像为 `mj_program/procurement-management-frontend:workflow-fix-20261113-092830`，镜像 ID 为 `sha256:05dab990a193aa49737216581b30bd9a99ec3b033a5d04ddda688cd1e6483140`。

候选镜像实际产物的 16 项浏览器回归通过。正式站点 5 项定向浏览器检查通过，覆盖桌面空账套十三分类、节点深链及刷新历史、390px 空账套、手机原分类规则和未登录跳转；其中模拟业务 API 全部拦截到隔离 mock。外部访问核验 63 个页面及资源文件与候选逐字节一致，前端和 API 就绪检查正常，未登录会话及账套接口均返回 401，门户注册表入口正常，生产账套及启用账套仍为 0。未写入生产业务数据，未执行回退。

发布、验证及回退材料保存在 `backups/apps/procurement-management/workflow-release-20261113-092830/`，包含 `published.json`、`verification.json`、原镜像和仅采购前端的回退配置；回退保留数据卷。
