# 订单基础信息清晰度

状态：2026-11-17 已正式发布此轮调整，见 [发布记录](order-contract-release-2026-11-17.md)。用户反馈订单右侧基础信息看起来分辨率低；本次仅调整本应用桌面详情的显示，不修改订单数据或权限。

## 原因与调整

- 基础信息原有 `text-gray-400` 标签在白底上的实测对比度约 2.60:1，改用平台标准 `text-slate-500` 后约 4.76:1。标签保持 12px，金额、日期、人员等主要查看值保持 15px。
- 甲乙方工商信息的标签与说明从 11px 统一为 12px，查看值从 12px 调整为 14px；保持原字段位置、截断提示和错误颜色。商机绑定区域及编辑态标签使用相同颜色规则。
- 订单抽屉原有入场动画使用 `both` 填充并持续声明 `will-change: transform`，结束后仍有恒等变换图层。仅在订单详情抽屉改用 `backwards` 填充并释放 `will-change`，结束后恢复 `transform: none`；不改动共享抽屉样式、宽度和原动画时长。系统减少动画设置下关闭该入场动画。

## 验证

- 隔离 Mock API 浏览器核对 1440 × 900（DPR 1）、1920 × 1080（DPR 2）：基础信息没有页面或面板横向溢出，没有浏览器错误，动画结束后祖先节点没有持续 transform / will-change 图层。另核对减少动画模式。
- `test:order-detail-stages`、`test:order-required-validation`、`test:workspace` 通过，覆盖独立业务页签、键盘导航、滚动、查看/编辑、必填错误定位和焦点、保存。生产数据未用于自动化写入。
- 前端构建通过，保留既有大分包提示。现有后端候选镜像在无网络、内存 SQLite 环境运行 438 项回归，436 通过、2 项跳过；没有修改后端源码。平台 `check --skip-secrets` 通过，本轮未校验 Secret。
- 截图与计算样式记录位于 `/tmp/mj-order-basic-readability-20261116/`：`before-1440.png`、`after-1440.png`、`after-1920.png`，均为测试数据，不是线上账号截图。

统一预览：[打开生产订单预览](https://oa.hzmaijie.com:4433/__preview/start?app=production-order-new)。预览服务正常，未登录入口返回 401；沿用原登录、业务权限和生产 API。没有绕过登录执行真实账号的视觉验收。
