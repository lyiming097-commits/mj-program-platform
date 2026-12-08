# 项目产品统计：后台模板列表调整

状态：2026-11-11 预览待用户确认，未正式部署本轮调整。

按 `apps/starter-app/frontend/src/components/examples/ExampleTable.vue` 和模板样式重做两个 Tab。使用商城已有颜色变量及 `PlatformTableFilterMenu`；桌面采用深色 Tab、双层表头、列下筛选、序号与首列固定、48px 明细行、全高列表和底部页码。项目与产品相邻，关联项目保留标签、用量展开和来源明细。统计说明放入按需打开的口径说明；产品汇总的额外项目条件放入折叠筛选行。

## 验证

浏览器使用真实商城外壳、路由和组件，业务 API 全部隔离模拟，截图数据名称均带“测试”。未使用生产账号或进行生产业务写入。

```bash
PLAYWRIGHT_MODULE=/tmp/mj-mall-viewport-tools/node_modules/playwright/index.mjs \
CHROMIUM_PATH=/home/h3c/.cache/ms-playwright/chromium-1228/chrome-linux64/chrome \
SCREENSHOT_DIR=apps/maijie-mall/docs/verification/project-products-template-2026-11-11 \
node apps/maijie-mall/frontend/scripts/project-products.browser.mjs

npm --prefix apps/maijie-mall/frontend run build
```

- 1440×960、1024×768：表头筛选、48px 行高、内部滚动、固定表头、鼠标拖动、方向键浏览、外层无横向溢出、分页保持在视口内。
- 筛选、分页和浏览器返回状态；翻页返回列表顶部；项目多选完成/取消、键盘 Escape 及焦点归还；产品汇总的负责人、状态及方案筛选。
- 项目用量展开、关联项目搜索、进入限定项目的产品明细、返回原汇总；错误重试、404、空数据、刷新与切换 Tab 的旧响应保护。
- 无权限时入口不可见且路由拒绝，不请求统计接口；390×844 手机保留电脑端查看提示，桌面列表隐藏，手机菜单没有新增入口。
- 本轮不改后端，未重复运行此前已通过的后端回归。预览使用正式 API 和原有登录权限；截图属于隔离测试证据，不代表当前生产业务数据。

结果见 [browser-results.json](browser-results.json)。构建成功；保留现有依赖注释和较大 chunk 提示。

| 尺寸 | 明细截图 | 产品汇总截图 |
| --- | --- | --- |
| 1440×960 | [项目产品明细](details-1440.png) | [按产品汇总](products-1440.png) |
| 1024×768 | [项目产品明细](details-1024.png) | [按产品汇总](products-1024.png) |

统一前端预览：<https://oa.hzmaijie.com:4433/__preview/start?app=maijie-mall>。登录后点击“进入预览”，在商城左侧打开“项目产品统计”。本轮不重建生产容器，原发布仍保留；用户确认后再正式发布。
