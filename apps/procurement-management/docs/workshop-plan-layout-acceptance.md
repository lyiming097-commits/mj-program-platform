# 排单计划表单布局

2026-11-10，按接单审批的紧凑表单样式调整桌面排单计划。

- 弹窗宽度收紧为 980px，使用平台白底、边框、圆角和控件参数，统一分区标题与内容间距。
- 需生产内容采用紧凑表格，选择列固定 48px，产品名称与编码分层展示；宽表在分组内部滚动。
- 计划生产日期与工艺工时并排展示，工序按顺序、名称和单位工时对齐；不足 960px 时改为上下排列。
- 生产时间统计按计划测算和实际记录分区，理论总时间突出显示，计划与实际的开始、完成时间成对排列。
- 正文独立滚动，底栏固定；保存错误在底栏上方展示。保留清单及统计的折叠、车间配置、日期草稿、权限和保存行为。
- 样式独立放在 `frontend/src/styles/workshop-plan.css`，由排单计划组件引入；移除 `workshop-board.css` 中对应旧规则。原手机工作台入口沿用既有实现。

## 验证

- 前端生产构建通过。
- 浏览器检查 1440×900、1024×768、1280×600、768×768：无页面横向溢出，底栏保持可见，日期与工艺在宽屏并排，宽表仅在分组内横向滚动。
- 检查鼠标位于生产清单时的纵向滚轮、键盘折叠与展开、日期保存、车间配置返回、缺工时计划、历史工艺转换、409 草稿保留及关闭未保存确认。
- 手机 390×844 原工作台入口回归通过。
- 验收使用临时数据库、上传目录及 Auth 替身，测试结束自动清理。

```bash
npm --prefix apps/procurement-management/frontend run build

PROCUREMENT_TEST_PYTHON="$PWD/.local/venvs/procurement-management/bin/python" \
node --test --test-concurrency=1 \
  --test-name-pattern='工艺只读|车间基础配置|缺工时|排单计划：|手机真实入口' \
  apps/procurement-management/frontend/tests/process-scheduling.integration.test.mjs \
  apps/procurement-management/frontend/tests/workshop.integration.test.mjs
```

截图位于 `docs/evidence/workshop-plan-layout/`，包含上述四种桌面尺寸。
