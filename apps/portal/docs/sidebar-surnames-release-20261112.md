# 门户侧栏姓氏正式发布（2026-11-12）

用户确认“部署”后，桌面门户侧栏正式显示：竞品调查（陈）、迈杰商城（苏）、财务报销（刘）。应用链接、业务权限和数据保持原行为。

发布以线上 `approval-settings-20261112-052637/source` 为基线，仅修改 `PortalApp.vue` 的三处姓氏。编译产物比对确认 JavaScript 只有三处文字及 Vue 自动生成的作用域标识变化，CSS 只有对应作用域和动画名称变化，其余资源与原版一致。未合入工作区其他待验收修改。

## 版本与回滚备份

- 正式镜像：`mj_program/portal-frontend:sidebar-surnames-20261112-142240`，同时更新 `server` 标签。
- 镜像 SHA256：`68bba9e127f790f11f4481e6ca72c194f8e2de9f512da7a93c953616293d44bf`。
- 主入口脚本：`/assets/index-B9USvqQa.js`。
- 发布资料：`backups/apps/portal/sidebar-surnames-20261112-142240/`。
- 写入前确认备份路径位于 `/dev/sda` 的 XFS，UUID 为 `b6a8a116-d267-4755-b300-758729d7750b`。旧镜像归档、旧静态资源、源码、运行配置和回滚配置均位于该新盘目录。镜像归档及 SHA256 校验见 `backup-integrity.json`。

切换时持有平台变更锁，只重建门户前端并重载现有网关。旧哈希资源继续保留；其他容器 ID 和镜像未改变。未迁移数据库、修改业务权限或写入业务数据。

## 验证

- 冻结源码正式构建通过，21 个应用清单检查通过（跳过 Secret 文件校验）。
- 发布前及发布后各通过 6 项菜单检查，覆盖 1440px、1024px 下三项名称、链接及可见性。发布后加载正式网址静态资源，业务 API 使用隔离模拟数据。
- 正式首页及全部 190 个静态资源与发布包逐一匹配，旧入口脚本仍可访问。
- 门户前端、后端及网关健康；门户健康接口正常，匿名访问模块接口仍为 401。统一预览服务保持运行。
- 初次切换后的验证遇到本机 Python 缺少 HTTPS 支持，自动恢复旧镜像；改用 curl 后验证旧版健康，再完成正式发布。过程见 `first-attempt.json`；最终成功以 `result.json`、`browser-public.json` 和 `apply.log` 为准。
- 页面截图：发布目录内 `public-competitive.png`、`public-maijie-mall.png`、`public-maijie-expense.png`，均为隔离模拟数据。

回退命令会校验当前镜像，避免覆盖后续版本：

```bash
python3 backups/apps/portal/sidebar-surnames-20261112-142240/release.py --rollback
```

正式入口：<https://oa.hzmaijie.com:4433/__preview/exit>。该入口退出前端预览并保留平台登录；已打开的页面刷新后可看到更新。
