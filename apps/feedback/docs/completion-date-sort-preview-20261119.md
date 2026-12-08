# 完成时间排序预览验证（2026-11-19）

桌面各任务列表的期望完成时间、预计完成时间表头增加双箭头，复用操作时间排序外观。
升序从早到晚、降序从晚到早，空日期始终在最后；再次点击同方向取消。
同时仅一列排序，切换后返回第一页，分页、URL、刷新和各视图偏好保留排序。
手机隐藏新增按钮并清除排序请求。

后端在筛选后、分页前按日期排序，同日期按创建时间及 ID 降序稳定排列。
新排序接口尚未发布时，Vite 预览读取全部有权查看的筛选结果后排序；
批次读取失败或数量不一致时显示失败，不展示部分排序结果。正式构建使用后端排序。
本次没有执行正式部署或修改业务数据。

## 验证结果

- `feedback_api.tests.FeedbackItemTests`：83 项通过，使用隔离 SQLite 测试库；
  包含两列双方向、跨页、空日期、相同日期、分类/阶段筛选、已删除记录及非法参数验证。
- 浏览器回归：`completion-date-sort`、`action-sort`、`accepted-time`、`estimated-completion`
  四个测试通过；覆盖切换、取消、键盘操作、页码、刷新、视图偏好、预览兼容、失败处理及手机回归。
- 使用真实 `scripts/frontend-preview.mjs` 启动仅绑定本地地址的隔离预览服务，
  使用隔离 Auth 和 mock 业务 API 复验完成时间排序测试，通过。
  没有调整运行中的统一预览权限或连接生产 API 执行写操作。
- 1440×960 截图已核对，1024×768 无页面横向溢出；390×844 不应用新增排序。
- Vite 构建通过，产物仅写入 `.codex-artifacts/feedback-date-sort/build` 用于验证，未替换生产产物。
- `git diff --check -- apps/feedback` 通过。

截图：`.codex-artifacts/feedback-date-sort/desktop.png`、
`.codex-artifacts/feedback-date-sort/unified-preview.png`。

预览入口：<https://oa.hzmaijie.com:4433/__preview/start?app=feedback>。
当前统一预览仍连接生产 API，真实数据的新增、修改和删除沿用原业务权限及审计。
