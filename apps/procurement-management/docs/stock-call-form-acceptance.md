# 库存调用登记表单布局验收

日期：2026-11-04。

## 范围

参考接单审批的桌面紧凑分区，仅调整备料中的库存调用登记。

- 桌面弹窗宽度 840px，受视口宽度约束；保持固定头部、底部操作和正文滚动。
- 产品数量、累计调用及本次登记后剩余数量使用摘要，去掉只读输入框；数量最多展示四位有效小数位，不展示末尾零。
- 本次数量、登记日期及经办人按两列排列，完成勾选与文字同行。数量范围、小数位数及必填日期在字段旁显示错误。
- 说明与附件采用横向字段；附件使用中文选择按钮，可查看待上传文件名并移除。沿用现有真实上传及失败重试。
- 历史记录默认折叠，保留编辑、原件查看、下载及催仓库处理入口和禁用说明。
- 编辑历史记录时数量只读，累计调用包含当前记录，剩余数量不重复扣除当前登记。

未修改后端、权限、库存扣减或执行流程；手机继续使用原节点表单。

## 验证

在隔离 Django SQLite 数据库、临时媒体目录和浏览器上下文中验收，结束后由测试环境自动清理数据及附件。

```sh
npm --prefix apps/procurement-management/frontend run build
PROCUREMENT_TEST_PYTHON="$PWD/.local/venvs/procurement-management/bin/python" node --test apps/procurement-management/frontend/tests/stock-call-form.integration.test.mjs
PROCUREMENT_TEST_PYTHON="$PWD/.local/venvs/procurement-management/bin/python" node --test --test-name-pattern='库存与成品缺口|普通产品备料附件失败重试' apps/procurement-management/frontend/tests/task-detail-autosave.integration.test.mjs
```

- 新增 3 项浏览器测试：1440×900、1024×768、768×1024 布局，390×844 手机回归；数量及日期校验、中文文件选择与移除、附件部分失败后重试、刷新恢复、历史编辑、完成勾选和未保存保护。
- 既有 2 项备料流程回归：库存与成品分配、零部件及生产分流、普通产品备料附件重试。
- 浏览器未报告运行错误；无页面横向溢出，桌面底部操作保持可见。构建沿用现有大 chunk 提示。

截图保存在 [evidence/stock-call-form](evidence/stock-call-form/)，包括桌面三种尺寸、手机、附件重试及历史记录。

## 移除人工完成勾选（2026-11-09）

桌面新建与编辑成品入库登记时移除“成品入库登记完毕”、对应样式和草稿/提交字段。保存执行登记即可完成登记操作；实际入库及备料进度继续依据仓储回执计算。

编辑接口的 `completed` 改为可选，省略时保留历史标记，避免备注、日期校对改写历史数据；其他备料表单和手机入口继续沿用共用字段。无需数据库迁移。

浏览器回归改为核对新建与历史编辑均无完成勾选、两次请求均不包含 `completed`，继续覆盖数量/日期校验、附件失败重试、历史编辑、未保存保护和手机布局。后端增加省略完成字段编辑历史记录的回归，确认不会据此增加进度。
