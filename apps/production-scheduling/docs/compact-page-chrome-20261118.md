# 桌面标题及接入提示空间收拢

2026-11-18：取消桌面应用外壳 `ps-context` 整行及工作区独立标题栏。侧栏继续标识当前页面，主标题保留为无障碍名称，不再占用可见布局空间。

- 任务列表将接入提示、刷新及新建方案合并到筛选区；甘特、部门资源、负荷及异常视图合并到各自筛选栏。
- 排程方案与资源调配复用既有面板操作区，加载或失败时提供可用的刷新入口。
- 原有排单保留搜索及导出，工艺工时保留新增及刷新；车间参数将刷新并入设置分类栏。所有桌面入口保留任务源及仓储未接通提示。
- 手机仍显示原导航上下文、标题和提示，原有办理、附件和设置入口不变。未修改接口、授权、业务数据或后端。

通过显式 `server.env.docker` 的统一前端构建。构建版前端连接隔离 Django／内存 SQLite，应用、启动与任务列表三组浏览器回归共 **21 项通过**，覆盖：

- 1440×900、1024×768 八视图、工艺工时及设置；断言桌面独立行不存在，主标题不占可见空间，接入提示保留，按钮完整可用，页面无横向溢出，筛选保持单外框。
- 分页、筛选、分组、甘特定位、草案批量加入及版本冲突保留、资源借调、历史导航和未保存保护，以及启动续期、身份切换及白名单撤销。
- 390×844 原有排单、六位数量报工、附件上传下载和手机工艺设置；导航上下文保持原样。

已人工核对代表截图：[桌面任务列表](evidence/compact-page-chrome-20261118/tasks-1440.png)、[1024 任务列表](evidence/compact-page-chrome-20261118/tasks-1024.png)、[1024 原有排单](evidence/compact-page-chrome-20261118/legacy-1024.png)、[部门资源](evidence/compact-page-chrome-20261118/resources-1440.png)、[排程方案](evidence/compact-page-chrome-20261118/plans-1440.png)、[设置](evidence/compact-page-chrome-20261118/settings-workshops-1024.png)、[手机排单](evidence/compact-page-chrome-20261118/mobile-legacy-390.png)。完整结果见[浏览器报告](evidence/compact-page-chrome-20261118/browser-tests.tap)。

[统一前端预览](https://oa.hzmaijie.com:4433/__preview/start?app=production-scheduling) 继续连接正式 API。入口未登录检查返回 401，真实白名单账号的预览核对由用户完成；本次未正式发布。
