# 承担部门与人员选择框对齐预览

2026-11-26 09:01（北京时间），申报／审核“修改费用承担人”弹窗中，部门框和该部门首位承担人框上下边缘对齐。修复前两个 32px 高选择框相差 4px，原因是人员框在 40px 金额输入框旁垂直居中；桌面人员行现统一顶部对齐。复用现有组件和尺寸，仅修改 App 内桌面样式，保留同部门多人、金额编辑及手机显示。已更新统一预览，未正式发布。

预览：<https://oa.hzmaijie.com:4433/__preview/start?app=maijie-expense>。

## 验证

显式使用 server.env.docker 标准隔离构建通过；1440／1024 下申报与审核 4 个浏览器场景采集尺寸，确认部门与首位人员框 top、bottom、height 一致，框高 32px，支持同部门两人和多个部门。编辑弹窗正常打开与取消，已核对截图。390px 手机回归通过。

会话与业务 API 全部使用隔离模拟数据，无生产业务写入。组件与隔离构建源码逐字节一致，统一预览 HTTP 200 并返回修复样式，没有部署前后端。

证据：backups/apps/maijie-expense/bearer-alignment-preview-20261126-005930/，含 before、source、dist、preview.patch、构建日志、修改前后浏览器脚本／截图／尺寸结果及 verification.json。备份确认写入 /dev/sda XFS（UUID b6a8a116-d267-4755-b300-758729d7750b），保留既有工作树修改。
