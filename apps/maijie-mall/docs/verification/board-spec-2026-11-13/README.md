# 教室板书规格联动验证

- 日期：2026-11-13；操作记录 MJ-20261113-015；已验证，待用户确认预览，未正式发布。
- 范围：桌面商城商品详情及方案选配；手机界面和交互保持原有行为。

## 规则

| 商品 | 主选项 | 可选关联项 |
| --- | --- | --- |
| 大屏配套板 | 86寸 / 98寸 | 分别为 2m×1.2m / 2.2m×1.4m |
| 幕布配套板 | 120寸 | 1.8m×1.2m、2m×1m |
| 幕布配套板 | 150寸、180寸 | 2m×1.2m、2m×1m |
| LED配套板 | 136 / 163 / 190 / 244 / 298 | 分别为 90 / 96 / 101 / 112 / 123 寸 |
| 单书写板 | 固定单板、微动单板 | 单板 |

关联项只显示合法选项，已有合法值优先保留，无效值改选首个合法值。初始化、旧快照恢复、切换款式/标准产品均应用约束；更正后重新匹配产品，防止隐藏的旧产品选择留在快照。档案未提供合法目标选项时阻止提交。屏幕“定制尺寸”沿用既有定制处理；没有标准产品的合法组合仍为待核价定制，不增加标准产品或更改价格。

## 验证

- `board-spec-options.browser.mjs`：60 项断言通过，覆盖四类全部映射、双入口提交、标准产品切换、乱序 LED 选项、幕布公共尺寸保留、旧快照纠正、其它商品、390px 手机与 1024px 切换。
- 同脚本预览模式：4 类商品在统一预览运行的 Vite（本机 22004）真实路由/抽屉通过；全部业务接口在浏览器隔离拦截，没有使用生产账号提交。
- `board-quantity-options.browser.mjs`：既有板面数量回归通过。
- `npm --prefix apps/maijie-mall/frontend run build`：通过（5854 模块，35.31 秒）；已有依赖注释与大包告警，不影响构建。
- `git diff --check`（ProductDetail.vue）及新增 JS 语法检查通过。
- 统一预览 health 返回 ok，maijie-mall 运行中；公共入口未登录返回 401，原访问限制保留。
- 人工查看 `curtain.png` 和 `preview-200.png`，尺寸选项及选中状态清楚，无新增布局样式。

运行浏览器回归时可使用：

```bash
PLAYWRIGHT_MODULE=/tmp/mj-mall-viewport-tools/node_modules/playwright/index.mjs CHROMIUM_PATH=/home/h3c/.cache/ms-playwright/chromium-1228/chrome-linux64/chrome MALL_TEST_OUTPUT=/usr/local/mj_program_platform/apps/maijie-mall/docs/verification/board-spec-2026-11-13 node apps/maijie-mall/frontend/scripts/board-spec-options.browser.mjs
```

只跑运行中预览时增加 `MALL_PREVIEW_ONLY=1 MALL_PREVIEW_ORIGIN=http://127.0.0.1:22004`（端口按当前预览进程核对）。截图为隔离测试数据，不代表生产商品价格或图库。

预览入口：<https://oa.hzmaijie.com:4433/__preview/start?app=maijie-mall>。

## 边界

未正式部署，未写生产数据库或修改产品档案；原登录、权限、审计不变。当前属于桌面选择阶段的约束，不是新增的后端全渠道数据校验。屏幕定制尺寸、其他款式沿用原流程。手机端未启用新约束。

## 后续发布

2026-11-13 14:14:31（北京时间）已随 [018](../../operation-log/records/MJ-20261113-018.md) 正式上线；上文“仅预览”是开发验证时的状态。最终前端镜像再次通过四类实际路由/抽屉验证。

## 幕布规则后续修正

2026-11-13 14:39:47（北京时间）已由 [024](../../operation-log/records/MJ-20261113-024.md) 发布 023：120寸仅显示 1.8m×1.2m；150/180寸仅显示 2m×1.2m，不再显示 2m×1m，并纠正旧选值。此次实际前端镜像通过六项真实路由/抽屉检查；上述双尺寸描述为 015/018 时期历史。
