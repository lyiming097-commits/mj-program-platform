# 费用明细分类筛选与日期排序

日期：2026-11-12。状态：用户确认后于 2026-11-12 17:45（北京时间）正式发布，统一预览继续保留。

## 使用方式与范围

- 桌面单据详情和审批详情的费用表头新增分类选框，选项来自当前单据实际费用，空分类显示“未分类”；支持单选和清空。
- 点击“费用发生日期”按升序 → 降序 → 原始顺序切换，并显示方向图标及 `aria-sort` 状态。
- 使用费用发生日期 `item.date` 排序；相同日期按原始明细顺序，空值和无法解析的日期始终排在末尾。
- 筛选与排序作用于整单明细，再按每页 20 条分页；改变条件回到第一页。分类筛选显示匹配笔数，单据总额仍为整单金额。
- 费用对象及原始序号保留，附件与问题标记仍指向原费用；打印仍包含整张单据的原始顺序与全部明细。筛选、排序不修改报销记录，也不产生审批未保存提示。
- 关闭重开、切换单据时重置筛选与排序。只在 768px 及以上展示新控件；手机保留原始明细顺序，桌面切换到手机时也按此规则显示。

复用共享 `PlatformTableFilterMenu`。本次业务实现仅涉及 `frontend/src/components/expense/ExpenseDetailDrawer.vue`；其中已有铁路客票税额来源展示修改保留。

## 验证结果

`npm --prefix apps/maijie-expense/frontend run build` 通过。

新增浏览器回归 `frontend/scripts/detail-filter-sort.browser.mjs`，1440×960、1024×768、390×844 全部通过。使用 26 条模拟费用覆盖：

- 整单三种排序顺序、超过一页的结果、分类与排序组合、页码重置、相同日期及缺失/无效日期。
- 分类选项、未分类、清空、键盘选择、Esc 焦点归还、菜单在视口内可见且可点击。
- 排序筛选后查看正确附件，标记原始第 22 条费用的问题；切换排序后问题仍对应原费用，能够正确取消标记。
- 筛选后打印仍为原始 26 条及原序；关闭、重开、切换单据重置条件，个人详情入口可排序。
- 手机不显示新控件，保留原序；桌面与手机断点切换后的行为正确。
- 无浏览器运行时异常；筛选排序及本地问题标记操作未发送业务写请求。

复现命令（先在本机启动 Vite）：

```bash
npm --prefix apps/maijie-expense/frontend run dev -- --host 127.0.0.1 --port 17912 --strictPort
PLAYWRIGHT_MODULE='/usr/local/python_env/mj_program/react_files/产品档案库/node_modules/playwright' \
EXPENSE_TEST_ORIGIN=http://127.0.0.1:17912 \
EXPENSE_TEST_ARTIFACT_DIR=/usr/local/mj_program_platform/.runtime/expense-detail-filter-sort-test \
node apps/maijie-expense/frontend/scripts/detail-filter-sort.browser.mjs
```

截图位于 `.runtime/expense-detail-filter-sort-test/`，包含两种桌面宽度的分类菜单、筛选结果及手机详情；已人工检查桌面菜单和筛选结果。这里是测试截图，不是回滚备份。

浏览器测试隔离全部登录与业务 API，未读写生产业务数据。未使用真实登录身份在统一预览中操作单据；统一预览服务健康检查通过，按首次授权访问启动应用源码。

## 预览

[打开迈杰报销统一预览](https://oa.hzmaijie.com:4433/__preview/start?app=maijie-expense)，使用原有登录及预览资格进入。打开“我的单据”或“待我审批”的详情即可查看新表头。

预览确认后已与费用必填、详情布局、退回提醒及发票金额列一并正式发布。

正式构建回归、上线校验、备份和回退说明见 [费用明细及退回交互发布记录](detail-improvements-release-20261112.md)。
