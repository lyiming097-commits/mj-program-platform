# 生产资料页签发布

2026-11-24 17:18（北京时间），经用户确认部署，产品档案前端正式更新为 `production-materials-20261124-171435`。

桌面“开发版本”更名为“生产资料”，对应详情区块、快捷导航及字段分组名称同步更新。该视图的列表和详情隐藏“原理图”，保留结构图纸、电路图纸、固件程序。内部字段标识、原数据及授权规则保留，手机入口保持原样。

本次以当前线上前端 `cooperative-a0-20261120` 的冻结源码为基线，仅更改三个业务源文件；共享组件及其他前端源码沿用线上版本。源码基线的 33 个静态文件与发布前容器逐文件一致，工作区其他价格、后端等修改未纳入。后端、数据库及其他现有平台服务容器身份与镜像保持不变，无数据库迁移。

生产构建使用 `python3 scripts/frontend-release.py build --app product-archive --env-file server.env.docker --source-root <冻结源码目录> --out-dir <候选目录>`。配置预检通过，镜像内 33 个文件与候选构建逐字节一致。此前六项版本浏览器回归通过，正式构建产物另通过 1440px、1024px、字段权限及 390px 手机四组浏览器检查；所有业务 API 使用隔离模拟，未写生产数据。

上线后前端健康；公网首页、index.html 及深层回退路径返回候选 HTML，入口保持 `no-store`，32 个编译资源指纹全部匹配；匿名业务 API 继续返回 401/403。manifest 及生成运行配置仅同步本应用前端镜像引用。

备份与证据位于 `backups/apps/product-archive/production-materials-20261124-171435/`，写入前已确认 `/dev/sda` XFS（UUID `b6a8a116-d267-4755-b300-758729d7750b`）。数据库 custom-format 归档通过 `pg_restore --list` 校验，旧前端镜像压缩包通过完整性校验；冻结源码、私有发布及回滚配置、文件指纹、浏览器截图和上线验证记录一并保留。

如需回滚，在平台发布锁内使用本次目录的 `rollback.private.json`，执行 `docker compose -p mj_program --project-directory /usr/local/mj_program_platform -f <本次目录>/rollback.private.json up -d --no-deps --no-build --wait --wait-timeout 180 product-archive-frontend`，并仅同步 manifest/runtime 的前端镜像引用。前端回滚不恢复数据库。

正式入口：<https://oa.hzmaijie.com:4433/product-archive/>，已打开页面刷新后生效。
