# 费用类型与费用说明拆列、必填

2026-11-12，已于 17:45（北京时间）正式发布。

## 行为

- 按截图将桌面单据详情及审批详情的“费用内容”拆成“费用类型”“费用说明”两列，并在桌面申请明细中使用同样的列。表头显示必填标识，说明支持换行；宽表的滚动范围同步扩展。
- 保留上一轮分类筛选、费用发生日期升序／降序／原序、分页以及原始费用的附件、问题标记关联。
- 编辑字段显示必填标识。点击提交审批，类型或说明为空、只含空白时，打开对应费用抽屉并显示字段级错误；修正后错误状态解除。草稿允许暂存未完成的说明。
- 服务端在提交时独立校验两项，返回原始费用序号；无发票、自驾费用同样要求说明。沿用 255 字限制，不使用报销事由填补费用说明。
- 历史详情中的空说明显示“未填写”，不改写历史数据。打印继续使用整单原始明细。
- 手机保留原有合并列和编辑布局，必填标识、错误提示与提交规则按本次“都是必填”的要求同步生效。
- Excel 填写说明同步标为必填；兼容导入后补填，最终提交时拦截空说明。

## 验证

- 前端构建通过；前端测试 145 项全部通过。
- 后端隔离容器测试发现 212 项：209 项通过，3 项依赖 PostgreSQL 并发能力的既有测试在内存 SQLite 下跳过。Django 系统检查通过。本次无模型或迁移变更。
- 新增后端测试覆盖 API 拒绝缺失／空白字段且不写库、草稿保存、第二条费用的序号提示、自驾必填及完整字段提交回显。
- 两组浏览器回归均在 1440×960、1024×768、390×844 通过：`detail-filter-sort.browser.mjs` 验证拆列及原筛选排序、分页、附件、问题标记、打印和手机布局；`required-expense-fields.browser.mjs` 验证两项缺失、纯空格说明、字段错误、草稿保存和补全后的提交载荷。
- 浏览器全部业务／会话请求使用模拟 API。后端测试容器关闭网络，仅挂载源码和共享认证代码为只读，使用内存测试数据库。未修改生产单据、权限或镜像。
- 原有测试中的窗口尺寸模拟、表头 HTML 提取和条件列宽检查同步适配；一条权限测试的有效自驾载荷补齐费用说明，使其继续验证原权限边界。

验证记录位于 `.runtime/expense-required-{backend-tests,unit,build}.log`；截图位于 `.runtime/expense-detail-required-test/`。已检查两列、分类菜单和必填错误的桌面截图。

浏览器复现（本机 Vite 启动于 17912）：

```bash
PLAYWRIGHT_MODULE='/usr/local/python_env/mj_program/react_files/产品档案库/node_modules/playwright' \
EXPENSE_TEST_ORIGIN=http://127.0.0.1:17912 \
EXPENSE_TEST_ARTIFACT_DIR=/usr/local/mj_program_platform/.runtime/expense-detail-required-test \
node apps/maijie-expense/frontend/scripts/required-expense-fields.browser.mjs
```

## 预览与发布边界

[统一预览入口](https://oa.hzmaijie.com:4433/__preview/start?app=maijie-expense)。预览服务已确认运行，使用当前工作区前端及原有登录、业务权限。浏览器验证使用同一源码及隔离 API，未借真实账号测试生产写操作。

前端与后端已正式部署，类型／说明必填校验已在线上生效；统一预览继续保留。

正式构建回归、上线校验、备份和回退说明见 [费用明细及退回交互发布记录](detail-improvements-release-20261112.md)。
