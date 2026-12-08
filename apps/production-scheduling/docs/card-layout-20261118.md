# 桌面卡片布局统一

生产排程原内容区整片白底，主体面板贴近页面边缘，筛选、统计和表格缺少清晰边界。此次沿用平台灰色画布、白色卡片和蓝色主操作，为桌面增加统一 12px 页面留白、8px 圆角、细边框及轻阴影。

- 原有排单、工艺工时和设置使用工作区卡片；七个 APS 视图沿用既有分区，统一卡片外观及间距。
- 任务列表筛选区、统计区、主表格独立呈现。四项统计使用可点击卡片，保留原筛选、禁用及选中语义；表格工具栏使用浅灰背景。
- 保留侧栏应用标题和平铺导航，不恢复内容区独立标题行。没有修改接口、业务值、办理逻辑或手机原有布局。

## 验证

使用显式 `server.env.docker` 的统一前端构建通过：

```bash
python3 scripts/frontend-release.py build --app production-scheduling --env-file server.env.docker --source-root /usr/local/mj_program_platform
```

构建版前端连接隔离 Django／内存 SQLite，未使用真实业务数据或生产用户会话：

- [应用浏览器回归](evidence/card-layout-20261118/app/browser-tests.tap)：10 项通过。覆盖八视图、工艺工时和设置，新增卡片边界、画布留白、背景差异、圆角及边框断言；同时检查侧栏标题无遮挡、门户 iframe、单外框、无闪黑、页面无横向溢出、草稿保护、授权及手机报工和附件。
- [任务列表专项](evidence/card-layout-20261118/task-list/browser-tests.tap)：6 项通过。覆盖统计、分页、筛选与历史恢复、草案及冲突保留、甘特定位、错误重试、权限撤销，以及 1440／1024 表头和固定列。1024 宽度下表格可视高度仍大于 250px。
- 人工核对 1440×900、1024×768 及 390×844 代表截图，表格区域独立滚动，分页保持可用；手机保留原有布局。

代表截图：[桌面任务列表](evidence/card-layout-20261118/app/tasks-1440.png)、[1024 任务列表](evidence/card-layout-20261118/task-list/tasks-1024.png)、[原有排单](evidence/card-layout-20261118/app/legacy-1024.png)、[部门资源](evidence/card-layout-20261118/app/resources-1440.png)、[工艺工时](evidence/card-layout-20261118/app/process-routes-1440.png)、[设置](evidence/card-layout-20261118/app/settings-workshops-1024.png)、[手机原有排单](evidence/card-layout-20261118/app/mobile-legacy-390.png)。完整截图和请求记录保存在同目录。

[统一前端预览](https://oa.hzmaijie.com:4433/__preview/start?app=production-scheduling) 使用工作区源码，继续连接正式 API 并遵守既有白名单。未登录入口检查返回 401，真实账号下的视觉确认由用户在预览中完成。本次未正式发布。
