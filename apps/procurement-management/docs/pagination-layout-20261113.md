# 采购任务列表底栏紧凑布局（2026-11-13）

当前阶段：用户确认发布后，已于 2026-11-14 13:01（北京时间）正式上线。[正式入口](https://oa.hzmaijie.com:4433/?app=procurement-management)与[统一前端预览](https://oa.hzmaijie.com:4433/__preview/start?app=procurement-management)沿用现有登录和业务权限；浏览器回归使用隔离数据库和测试身份，没有写入生产业务数据。

## 布局

- 流程节点和进度视图共用 `WorkbenchPagination`，统计靠左，右侧依次为每页数量、上一页、页码和下一页。
- 控件高 30px，上下内边距 5px，含顶部边框的底栏高约 41px。每页数量固定 112px，限制实际的紧凑选择器根节点，并使禁用状态保留相同占位。
- 窄列表中的统计单行省略，悬停或键盘聚焦显示完整统计，Escape 可关闭说明。分页控件保持一行，表格横向滚动不带动底栏。
- 样式限定于采购分页组件；统计口径、20/50/100 每页选项、分页事件、URL 状态和手机原布局保留。共享平台组件、后端和生产配置没有调整。

## 验证

前端生产构建通过；Django 系统检查无问题。分页既有用例 4 项通过，新增底栏用例单独复跑 1 项通过，列表与详情独立滚动及门户 iframe 回归 2 项通过，共 7 项定向浏览器回归通过。普通、窄分栏、空列表和加载状态截图已人工核对。

新增浏览器断言覆盖两种桌面视图在 768×900、1024×768、1440×900 的控件尺寸、单行对齐和无横向溢出，以及 340px 分栏、统计悬停/焦点/Escape、空列表、加载与禁用说明。既有用例定位同步到当前控件名称、字段描述和账套 URL 状态；筛选恢复使用现有 URL 契约。既有分页和滚动用例覆盖 390×844 手机回归。

复现命令（仓库根目录；独立 Python 环境依赖安装自本应用 `backend/requirements.txt`）：

```bash
npm --prefix apps/procurement-management/frontend run build
PROCUREMENT_TEST_PYTHON="$PWD/.local/venvs/procurement-management/bin/python" \
CHROMIUM_PATH=/home/h3c/.cache/ms-playwright/chromium-1187/chrome-linux/chrome \
node --test --test-concurrency=1 \
  apps/procurement-management/frontend/tests/workbench-pagination.integration.test.mjs \
  apps/procurement-management/frontend/tests/task-workspace-scroll.integration.test.mjs
```

统一预览阶段已核对实际 Vite 模块及样式包含本次修改，未登录访问仍跳转平台登录。正式版本使用 `mj_program/procurement-management-frontend:pagination-20261114-045304` 镜像。

源码修改前备份、构建和测试日志、差异及截图位于 `backups/apps/procurement-management/pagination-layout-20261113-090400/`。写入前已核实该路径为 `/dev/sda` 的 XFS，UUID `b6a8a116-d267-4755-b300-758729d7750b`。

## 正式发布（2026-11-14）

发布前重新核实新盘挂载，备份受影响源码、运行配置、原前端镜像和采购数据库，数据库归档通过 `pg_restore --list` 校验。以线上 `workflow-fix-20261113-092830` 对应源码为基线，核对待发布前端只有底栏组件、两个调用页面和对应测试的差异；保留账套来源和默认流程节点修复。共享组件沿用已发布基线，仅替换采购前端容器，其他平台容器 ID、运行时路由及注册表配置均未改变。

候选镜像生产构建通过，实际构建产物的分页与滚动 7 项定向浏览器回归全部通过。正式页面再通过底栏布局、窄分栏、空状态、加载提示及未登录跳转 2 项浏览器复核，外部访问的 63 个页面及资源文件与候选逐字节一致，深链刷新、API 就绪和门户注册表入口正常，匿名会话与账套接口仍返回 401。正式浏览器中的业务请求均转向临时测试数据库；没有写入生产业务数据或变更权限。采购前后端、数据库及物料和仓储同步服务均健康，未触发回退。

正式镜像 ID：`sha256:f14172bfb69d8894d59048becb98e6ef41c56c9827c83a8464c3b59bd33c19c4`。

发布备份、镜像、数据库归档、源码差异、候选及正式浏览器日志和截图、`verification.json`、`published.json` 及自动回退脚本保存在 `backups/apps/procurement-management/pagination-release-20261114-045304/`。回退配置只恢复原采购前端镜像，保留业务数据卷。
