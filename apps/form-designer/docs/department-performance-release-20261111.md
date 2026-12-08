# 部门组件与打开速度优化正式发布（2026-11-11）

用户确认“发布吧”后，审批前端于 2026-11-11 15:39（北京时间）完成发布。正式入口：https://oa.hzmaijie.com:4433/__preview/exit ，退出预览并保留平台登录。

本次包含部门下拉选择、名称/编号/拼音/首字母搜索及名称回显，以及首页申请打开时并行读取数据、按需加载流程设计器。首页布局、三分之一屏侧栏、业务权限和草稿保护保持。部门后端已在此前授权中更新，本次只发布审批前端，不涉及数据库迁移或其他应用部署。

## 发布与回滚

- 发布目录：`.runtime/approval-department-performance-20261111/`。
- 以上一正式发布 `approval-record-layout-20261111-052919/source` 为基础，只叠加 13 个业务文件和 3 个测试/支持文件。修改前快照与正式基线一致，共享 UI 与基线一致；冻结构建与已验收预览构建逐文件哈希相同。
- 新前端镜像：`sha256:6128e48c8600fb226a9ba9a22b50a0812c7ebc6f16f56b67f8f797cb1f3472d2`。
- 旧前端镜像：`sha256:25eecfeb7d832731de8d6e47cfef32d7973963e7ce82ac36fafec71e2a77e990`。
- 保留旧哈希静态资源，旧页面仍可读取资源。只包含审批前端的 Compose 配置在平台变更锁内执行 `--no-build --no-deps` 切换；其他服务容器 ID 和镜像保持不变。
- 备份 `previous/approval-before.dump` 为 109,182 字节，已通过 `pg_restore --list` 校验。私有运行和回滚配置保存在发布目录。
- 必要时运行 `python3 .runtime/approval-department-performance-20261111/release.py --rollback`。脚本拒绝覆盖后续的新前端版本，前端回滚不恢复数据库。

## 验证

- 冻结源码 TypeScript/Vite 构建通过。
- 正式构建检查：并行加载与权限/重试 3 项、首页及手机入口 14 项、15 类表单组件与上传链路 14 项通过。写入测试仅使用隔离 API/PostgreSQL，门户测试使用当前正式门户静态产物。
- 正式网址的 HTML、JS、CSS（包含设计器异步分块）与发布包一致，旧资源哈希也正确；网关、审批前后端/数据库和门户前后端均健康，匿名目录接口仍返回 401。
- 已退出统一预览，使用正常登录的刘毅明账号实测正式首页：“测试申请”连续三次打开为 1084、1072、1040 ms；41 个部门正常展示，`cpb` 与 `chan-pin bu` 均找到产品部，选择及清除正常。也已打开本人旧测试申请详情并查看流程记录。
- 真实验证无页面运行错误，没有保存草稿、修改流程或提交申请。计时为服务器测试浏览器结果，不代表所有终端和网络；手机验证仍为浏览器视口和钉钉 User-Agent 回归。
- 隔离测试 API、PostgreSQL 和测试网络已清理。

证据：`source-manifest.json`、`approved-source-changes.json`、`preview-build-equivalence.json`、`prepared.json`、`built-*.log`、`result.json`、`containers-before.json`、`containers-after.json`、`live-verification.json`、`live-department.png`、`live-detail.png`、`completion.json` 和 `final-health.json`。
