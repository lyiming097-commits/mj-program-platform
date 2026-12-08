# 屏幕型号选择

## 行为

桌面商城首页和方案选品的“讲台显示器系列产品”卡片按 `commodity_products` 显示实际型号、触控规格和该型号价格，每项提供独立选择入口。方案选品仍保留原选配和定制入口，选中项及方案快照保存实际产品 ID、型号和配置价格。详情选配项显示完整型号。

触控规格优先读取产品商品属性 `commodity.fields` 的“触控规格”，缺失时使用实际产品名称。不会按型号后缀猜测，也不会将电容标成电磁。价格缺失提示“价格待维护”，有效零价保留。卡片根据型号数量自然撑开，窄卡片分行显示，避免固定高度裁切。新增显示和样式仅适用于桌面，手机保持原入口。

2026-11-02 核对的既有型号：

| 商品 | 电容屏 | 电磁电容屏 |
| --- | --- | --- |
| 21.5 寸单屏 | IWCP-B21CD | IWCP-B21MD |
| 23.8 寸单屏 | IWCP-B23CD | IWCP-B23MD |
| 21.5 寸双屏 | IWCP-C21CD | IWCP-C21MD |

## 标准版组合屏归属

标准版组合屏原来未绑定商品，因此被自制设备商城的商品归属规则过滤。已在产品档案内通过既有绑定服务补齐，再通过商城原有目录同步读取，不修改商城筛选规则。

- 产品档案 ID：656；商城产品 ID：237。
- 金蝶代码：`9.1.20.0022`；型号：`IWCP-D2410MD02`。
- 商品：组合屏（标准版），商品 ID：126。
- 安卓版 `IWCP-D2410MD` 的生命周期为“拟淘汰”，此次保持不变。
- 执行前本机备份：仓库根目录 `backups/apps/product-archive/product-archive-db-20261102-065018.dump`。
- 执行结果：仓库根目录 `.codex-artifacts/mall-standard-display-apply-20261102.json`。

产品档案维护命令默认只输出计划；执行需要填写实际维护来源：

```bash
python manage.py configure_standard_lectern_display
python manage.py configure_standard_lectern_display --apply --operator '实际维护来源'
```

命令按金蝶代码核对型号、名称、产品域、分类、状态及生命周期；有冲突时停止，不转移已有归属、不覆盖同名商品。重复执行不重复建商品，写入记录保存在产品档案操作历史。此修复无需数据库迁移，也不需要为此发布无关的后端改动。

## 预览与验证

前端已于 2026-11-02 经用户确认后正式部署。正式入口：

https://oa.hzmaijie.com:4433/maijie-mall/#/projects

仍处于预览会话时，先访问 `https://oa.hzmaijie.com:4433/__preview/exit`，再打开正式入口。统一预览入口仍可用于后续开发：

https://oa.hzmaijie.com:4433/__preview/start?app=maijie-mall

使用已有平台管理员登录态，保持原业务权限。预览连接正式 API，新增或保存仍会写入正式业务数据。

截图中带“方案商品 / 添加产品 / 产品清单”和“商城选品、购物车、临时产品、方案已有”四个来源的界面，属于产品销售方案的选品抽屉。入口为“我的项目 → 对应项目 → 打开方案 → 添加产品 → 商城选品”，再选择“自制设备 → 智能讲台系列产品 → 讲台显示器系列产品”。项目销售方案则在具体教室内添加产品。预览启动默认进入商城首页，需要再进入“我的项目”；商城首页的搜索不是此方案入口。

验收时进入自制设备的讲台显示器分类，分别从商城和方案选品选择非代表型号，检查详情、价格及加入方案后的完整型号；标准版组合屏应可选。

已验证前端构建、1440/1024 桌面六型号与价格显示、卡片无裁切、键盘选择、两种型号分别保留、实际型号和价格进入方案快照、商城型号选择、390 手机原入口，以及既有单双屏支架选配回归。浏览器验证使用隔离 mock API，真实登录态页面仍需预览验收。

```bash
node apps/maijie-mall/frontend/scripts/screen-variants.browser.mjs
node apps/maijie-mall/frontend/scripts/screen-compatibility.browser.mjs
npm --prefix apps/maijie-mall/frontend run build
# 产品档案隔离测试环境
python manage.py test product_archive.test_standard_lectern_display
```

浏览器脚本支持 `PLAYWRIGHT_MODULE`、`CHROMIUM_PATH`；型号测试支持 `MALL_TEST_OUTPUT`。本次 mock 截图保存在仓库根目录 `.codex-artifacts/mall-screen-variants/`。产品档案命令的 4 项隔离测试覆盖只读预览、绑定及幂等和审计、淘汰产品保护、维护来源及配置冲突保护。

## 正式发布记录（2026-11-02）

发布前通过线上静态资源反向核对隔离源码基线，92 个入口及资源在归一化构建文件名、Vue 作用域哈希、空行和公开钉钉企业 ID 后一致；候选构建保留原钉钉企业 ID。此基线上仅加入屏幕展示所需的 5 个文件变更。工作区中待发布的支架兼容、报价行编辑、合作费等修改保留在原处，未混入本次发布；没有发布后端或运行迁移。

- 线上前端镜像：`sha256:4b1e3f089261ad1b414f93c6926ae8a51a9ebcd7591064fdbd61602073eb5d42`。
- 回滚标签：`mj_program/maijie-mall-frontend:before-screen-variants-20261102-071752`。
- 本机数据库备份：`backups/apps/maijie-mall/maijie-mall-db-20261102-071751.dump`，已由备份工具验证归档。
- 本机原镜像备份：`backups/apps/maijie-mall/frontend-before-screen-variants-20261102-071752.tar`。
- 发布证据：仓库根目录 `.runtime/mall-screen-release-20261102-071752/`，包含 `release.patch`、基线核对、构建日志、前后镜像身份与 `deployed.json`。

候选正式构建及公网正式资源均通过 1440、1024、390 浏览器验证：从真实方案页点击“添加产品”，桌面查看六型号并打开对应型号选配，手机保留原入口。浏览器拦截并模拟全部业务 API，没有写入真实业务数据；这不替代真实账号的权限验收。公网首页逐字节匹配候选构建，商城 readiness 返回 200，前后端健康正常，商城后端、产品档案后端和网关的容器身份保持不变。新镜像保留旧哈希资源供已打开页面使用。
