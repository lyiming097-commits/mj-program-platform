# 工艺工时独立导航

2026-11-18：将桌面工艺工时从设置中提取为平铺侧栏入口，位于“生产异常”之后、“设置”之前。此次仅修改生产排程前端及对应文档和浏览器回归，尚未正式发布。

## 实现与兼容

- 新页面：`/production-scheduling/process-routes/`，独立加载工艺物料、分页、工序及工时编辑抽屉，继续使用既有 `/settings/process-routes` 和 `/items` API。
- 桌面设置默认显示车间参数，保留应用权限分类。手机仍通过设置中的“工艺工时／车间参数／应用权限”三个分类使用原功能，不增加独立手机导航。
- 桌面旧 `/settings/?tab=process` 链接通过 `replaceState` 转换到新路径，保留 `item`、嵌入参数及 hash。带物料 ID 的链接按需打开对应工艺抽屉，不要求物料出现在列表第一页。
- 桌面下达及装配下发中的工艺维护链接指向新页面；手机维护链接保留旧设置路径。
- 新工作区继续向外壳传递 dirty／busy 状态，保留导航、关闭、历史前进后退、刷新和身份切换保护。列表和物料详情请求均忽略过期响应，避免迟到响应覆盖新工作区或新草稿。
- 截图检查发现，设置表格原用 `aps-table`，其样式依赖 APS 页面懒加载。桌面工艺与设置表格改用本 App 全局已加载的 `pm-table`，避免直接进入或刷新时样式缺失；手机表格保留原样式与局部横向滚动。

## 验证

按正式公开参数构建，未替换生产静态资源：

```bash
python3 scripts/frontend-release.py build --app production-scheduling \
  --env-file server.env.docker --source-root /usr/local/mj_program_platform
```

- 前端构建通过，公开配置来源检查通过，仅传递声明的 `VITE_API_BASE_URL`。
- 使用构建版前端、隔离 Django 和内存 SQLite 运行 `app.browser.test.mjs`、`bootstrap.browser.test.mjs`：完整 15 项通过。
- 表格样式修正后，3 项工艺导航、旧物料链接和手机工艺回归通过；最终工作区请求隔离调整后复测相同 3 项及 6 项启动回归，详见 [最终浏览器测试记录](evidence/process-routes-nav-20261118/final-browser-tests.tap)。
- 检查 1440×900、1024×768 的导航选中、表格占满正文宽度、行高、页面无横向溢出；回归 390×844 原设置分类、工艺草稿取消与放弃。
- 验证六位小数工时保存后重新读取、旧链接物料定位、刷新、浏览器历史保护、同身份续期保留草稿、身份切换隔离与白名单撤销。
- 完整回归同时通过桌面原八视图、无闪黑、资源借调与草稿保护，以及手机六位报工和附件上传下载。
- 后端接口和模型未改动，无需新增迁移。隔离测试数据未写入生产业务库。

截图与接口测量保存在 [本次证据目录](evidence/process-routes-nav-20261118/)：

- [1440×900 工艺工时](evidence/process-routes-nav-20261118/process-routes-1440.png)
- [1024×768 工艺工时](evidence/process-routes-nav-20261118/process-routes-1024.png)
- [390×844 手机原设置入口](evidence/process-routes-nav-20261118/mobile-process-routes-390.png)

[统一前端预览](https://oa.hzmaijie.com:4433/__preview/start?app=production-scheduling) 读取当前工作树并连接正式 API。未登录入口检查返回 401，保持原登录及白名单限制；本次没有使用真实用户会话执行正式业务办理。完整界面验收以上述隔离环境为准，待用户确认预览后安排正式发布。
