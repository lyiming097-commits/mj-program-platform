# 产品档案价格交互与说明书二维码发布

发布时间：2026-11-17 10:32:02（北京时间）。用户确认部署后，正式发布前端 `price-manual-20261117-022544`，当前健康运行。

本轮上线自制设备 BOM 价格确认、左侧选择后编辑及价格/备注自动保存、只看提交筛选、一次居中二次确认提交、操作表头和选择顺序稳定；价格校验仅展示至 A1，并绑定提交选择。校验备注上方固定显示上一阶段只读内容，缺失时保留空白。说明书三个网址的“复制网址”左侧增加“二维码”，点击打开图片并自动复制 PNG，失败可重试或下载。

仅替换产品档案前端。与上一正式分类发布归档对比，11 个新增/变化前端源文件均属于本轮功能；分类修复保留。生产后端的价格模块、模型、路由和现有迁移已与工作区一致，数据库已迁移到 0085，无需新增迁移或后端切换。正式构建使用真实业务接口，预览模拟不进入正式业务流程。

验证：前端构建通过；二维码 11 项浏览器回归通过；正式编译资源的 2 项浏览器检查覆盖 BOM 选择、自动保存、确认提交、校验/审核只读备注，以及真实剪贴板 PNG 独立解码，API 均使用 mock。旧镜像与源码、数据库 custom-format 备份均已校验，候选镜像 33 个文件与冻结构建逐字节相同。正式入口和深层路径返回新 HTML，32 个编译资源校验一致，入口禁缓存，匿名业务 API 保持 401/403。前端健康，切换前后后端及其他容器身份与镜像未变，未重载网关。全平台遮罩静态检查仅报告报销模块两处既有问题，本次产品档案无相关报错；共享遮罩 9 项浏览器回归通过。

备份及发布证据：`backups/apps/product-archive/price-manual-20261117-022544/`，实际落在 `/dev/sda` XFS（UUID `b6a8a116-d267-4755-b300-758729d7750b`）。包含 `previous/product-archive.dump`、`previous/frontend-image.tar.gz`、`current-source.tar.gz`、冻结编译产物、独立发布/回滚配置和 `evidence/` 验证记录。

如需回滚，在平台发布锁内使用本次目录的 `rollback.private.json`，以 `docker compose -p mj_program --project-directory /usr/local/mj_program_platform -f <本次目录>/rollback.private.json up -d --no-deps --no-build --wait --wait-timeout 180 product-archive-frontend` 恢复前一个分类发布镜像，并仅同步 manifest/runtime 的前端 image 引用。无数据库迁移，不应为前端回滚恢复数据库。

正式入口：<https://oa.hzmaijie.com:4433/product-archive/>，已打开页面刷新后生效。
