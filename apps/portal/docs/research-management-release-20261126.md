# 首页产研管理分类正式发布

2026-11-26 13:00（北京时间），按用户“部署”授权，桌面首页“产品管理”更名为“产研管理”，原“其他应用”的全部入口追加到该分类并移除原标签。左侧导航同步调整；原型版本管理、物料管理及当前用户有权看到的其他原分组入口保留原地址和权限。手机端分类保持原样。

发布以线上镜像 `83ae9ccdbc08145602f3bd49c849d377e3168eb696db11a9c750ca39b9ac103a` 对应的源码快照为基线，仅修改 `PortalApp.vue` 的分类名称和桌面合并逻辑；共享组件沿用线上版本。构建通过 `frontend-release.py build --app portal --env-file server.env.docker --source-root ... --out-dir ...`，生产配置预检通过。

## 版本和备份

- 正式镜像：`mj_program/portal-frontend:research-management-20261126-045422`，同时更新 `server` 标签。
- 镜像 SHA256：`d23a3927269807ad69a5b43834e0a2a271e18887ed0f337c82da42f34d93e52a`。
- 正式入口脚本：`/assets/index-DjKlUmeA.js`。
- 发布和回滚资料：`backups/apps/portal/research-management-20261126-045422/`，包含旧镜像、旧静态文件、源码、运行配置、SHA256 清单、候选源码、批准补丁与验证结果。
- 写入前及切换前核验备份路径位于 `/dev/sda` XFS，UUID 为 `b6a8a116-d267-4755-b300-758729d7750b`。

持有平台发布锁，只重建门户前端并重载现有网关；所有其他运行容器的 ID 和镜像保持不变。首次尝试因另一项发布持锁而退出，未切换服务；锁释放后重验备份、源码、产物和当前版本，再成功发布。未执行数据库迁移、权限修改或业务数据写操作。

## 验证

- 候选与正式网址各通过 4 个隔离浏览器场景：1440px／1024px 桌面合并分类、入口打开及刷新；390px 手机原分类；没有旧版售后对比准入时不显示该入口。
- 浏览器加载真实候选／正式静态资源，身份、业务 API 和目标应用页面使用模拟数据，未使用真实账号操作业务。
- 首页和 190 个静态资源逐一比对发布包一致，旧入口脚本仍可访问。
- 门户前端、后端及网关健康；门户健康 API 正常，匿名模块请求保持 401；统一前端预览服务健康。
- 结果：发布目录 `result.json`、`browser-candidate.json`、`browser-published.json`；截图在同目录 `evidence/`。

回退命令会核对当前镜像和运行配置，避免覆盖后续版本：

```bash
python3 backups/apps/portal/research-management-20261126-045422/deploy.py --rollback
```

正式入口：<https://oa.hzmaijie.com:4433/__preview/exit>。该链接退出预览并保留平台登录，刷新后显示正式首页。
