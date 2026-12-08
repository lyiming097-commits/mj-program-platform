# 教室板书商品卡片封面

教室板书系列商品按具体产品款式保存商城封面。管理员在共享商品详情的主图库或放大图库选择已有图片并点击“设为卡片封面”，立即保存；“恢复默认封面”清除该款式的手工设置。普通用户只查看封面标记。

有效封面的优先级为：存在的手工图片槽位、唯一图片、档案原封面。多图无档案封面且没有有效手工设置时，该款式不参与轮播。缺失的手工槽位保留配置并按默认规则回退；同槽图片替换后使用新图。

首页卡片将代表款的有效封面放在最前，其余依照已有款式顺序，每款一张，无四张上限。只有一张时隐藏切图按钮，全部缺图时沿用占位。详情完整图库、其他类别的四图规则和购物车／方案快照维持原行为。

## 数据与接口

- 商城 `Product.card_cover_slot` 是可空字符串，由迁移 `0073_product_card_cover_slot` 新增。产品档案同步不写此字段。
- `PUT /api/maijie-mall/products/{id}/card-cover` 接收 `{"slot":"detail-1"}`，或 `{"slot":null}` 恢复默认。
- 服务端沿用 `product.admin` 权限，核验板书商品归属，并通过已有产品档案 API 重新核对图片槽位。仅允许当前产品图库的 `cover`、`detail-1` 至 `detail-4`、`other-N`；排除尺寸图和其他产品图片。
- 成功返回商品摘要，前端只采用封面字段，避免覆盖用户价格；同时更新当前卡片、清除商品列表缓存，并记录修改前后槽位的审计。失败不更改已保存设置。
- 详情、列表和款式摘要统一返回 `card_cover_supported`、`card_cover_slot`、`card_cover_effective_slot`、`card_cover_source`、`card_cover_image_url`。有效封面 URL 保留已有图片 revision 参数。
- 详情图库可能比周期同步更新，手工选图成功时将已核实的当前产品图片快照同步到商城，仅刷新 image 媒体，不触及其他附件。

## 验证

```bash
python manage.py check
python manage.py makemigrations --check --dry-run
python manage.py test maijie_mall_api.test_card_covers maijie_mall_api.test_product_source maijie_mall_api.test_category_loading
node apps/maijie-mall/frontend/scripts/card-covers.browser.mjs
node apps/maijie-mall/frontend/scripts/product-image-quality.browser.mjs
npm --prefix apps/maijie-mall/frontend run build
```

Python 命令在商城后端环境运行。封面浏览器脚本支持 `PLAYWRIGHT_MODULE`、`CHROMIUM_PATH`、`MALL_TEST_OUTPUT`。默认使用商城后端 Docker 镜像，在只读代码挂载、无生产卷或凭据的独立容器中启动内存 SQLite 并执行全量迁移；只将临时接口绑定到主机回环地址。可用 `MALL_TEST_PYTHON` 指定已安装商城依赖的 Python 环境，或用 `MALL_TEST_IMAGE` 指定完整依赖镜像；旧镜像可用 `OLEFILE_WHEEL` 临时补齐当前工作树的依赖。夹具始终强制内存 SQLite，不读取生产数据库。

浏览器经真实 Django 封面接口、权限校验、序列化、ORM 和审计完成保存及刷新回读；产品档案与账号为合成数据。覆盖七个有效款式封面、缺图、多图无封面、只读权限、恢复默认、失败保留、重复提交保护、抽屉关闭保护、键盘焦点，以及 1440×960、1920×1080、1024×768、390×844 的详情／图库／卡片。迁移检查使用隔离 SQLite，不代表已对生产 PostgreSQL 执行迁移。

## 预览边界

统一前端预览：<https://oa.hzmaijie.com:4433/__preview/start?app=maijie-mall>。前端从当前工作树热更新，登录、权限和 API 仍为生产环境。

本次没有部署后端、没有迁移生产库。旧生产 API 尚无封面配置字段时，预览按已有同步图片计算默认封面，并明确显示“封面设置待发布后启用”，禁用保存。新增保存链路在上述隔离环境验收；正式发布并完成迁移后，统一预览和正式前端才可调用生产保存接口。发布需等待用户确认，并按商城约定完成备份、迁移、健康检查和上线验证。
