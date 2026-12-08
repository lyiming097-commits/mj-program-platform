# 平台开发入口

- 开发、修改或评审本平台应用时，先使用并阅读 [mj-platform-standards](skills/mj-platform-standards/SKILL.md)，再按其任务路由读取参考；这是全平台规范的统一入口。
- 同时遵守目标 App 的 `AGENTS.md` 和 README。用户当前要求优先，保留工作树中不属于当前任务的修改。
- 操作/API 细节保留在 [每次运行必读](ai写代码前必读/README.md)，不要把旧实现的差异当成默认规范。
- 不使用 agent 协作工具，除非用户明确改口。
- 当前用户要求（2026-10-29）：前端修改先在统一前端预览中快速查看；用户确认完毕后再一次性正式部署。不要把热预览当成正式发布，也不要继续沿用此前“做完自动部署”的约定。预览连接生产 API，保留原登录、业务权限及操作审计；不为预览放开权限。正式发布仍完成必要备份、健康检查与上线验证，保留无关工作。
- 当前用户要求（2026-12-01）：数据库、附件、镜像和源码回滚备份统一写入 disk1～4 的 mergerfs 备份存储池；disk2～4 的旧文件已按用户授权清除。平台继续使用 `backups/`，统一存储为 `/data/backup-pool/mj_program_platform`；`/data/disk1/backups/` 保留兼容入口。新建备份不得散落到 `.runtime`、`.local`、`/tmp` 或系统盘。写入前运行 `python3 scripts/check-backup-storage.py backups`，核验 `mj-backups` 存储池及四块 XFS 磁盘的 UUID；不能继续仅校验原 `/dev/sda`。挂载异常时先恢复，不得回退到系统盘。布局、开机依赖和原有数据库的 XFS 例外见 [服务器备份存储](docs/operations/backup-storage.md)。
- 生产前端构建必须显式指定 `server.env.docker`，隔离源码构建统一使用 `python3 scripts/frontend-release.py build --app <app-id> --env-file server.env.docker --source-root <隔离源码根目录>`。不得直接以裸 `npm run build` 的产物替换生产，也不得把完整生产环境或 Secret 复制到前端目录。标准 App 发布入口对包含前端的应用执行配置预检，Auth 额外执行候选镜像登录验证；自定义发布也必须运行同一检查，缺参时不得删掉校验、写死企业 ID 或在测试 URL 补 corpId 来绕过。具体命令、范围及验证见 [生产前端构建防漏配置](docs/operations/frontend-release-config.md)。

<!-- CODEGRAPH_START -->
## CodeGraph

In repositories indexed by CodeGraph (a `.codegraph/` directory exists at the repo root), reach for it BEFORE grep/find or reading files when you need to understand or locate code:

- **MCP tool** (when available): `codegraph_explore` answers most code questions in one call — the relevant symbols' verbatim source plus the call paths between them, including dynamic-dispatch hops grep can't follow. Name a file or symbol in the query to read its current line-numbered source. If it's listed but deferred, load it by name via tool search.
- **Shell** (always works): `codegraph explore "<symbol names or question>"` prints the same output.

If there is no `.codegraph/` directory, skip CodeGraph entirely — indexing is the user's decision.
<!-- CODEGRAPH_END -->
