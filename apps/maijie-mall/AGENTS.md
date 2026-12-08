# App Development Rules

These rules apply to `apps/maijie-mall/`.

## 操作进度与回滚台账

- 用户要求（2026-11-12）：后续迈杰商城的每次操作都记录到 `docs/operation-log/`，以 [进度清单](docs/operation-log/README.md) 为入口。
- 开始任务先查现有台账，创建带唯一编号的详情记录并列出待办；执行过程中逐项记录关键操作、时间、命令或脚本、结果及失败处理，结束前同步总清单。同一任务的连续只读查询可以合并记录；修改台账本身归入当前记录。
- 调查、代码和文档修改、预览、正式部署、数据及配置维护、失败尝试、回滚都要记录。状态必须区分进行中、已验证、待用户确认、已发布、已执行、失败和已回滚；未执行的恢复步骤不得写成恢复成功。
- 每次改变状态前记录基线和恢复点：实际文件差异/源码指纹、镜像、迁移与数据范围、备份路径及校验信息；工作树有未提交修改时保存本次编辑前的实际内容，禁止把 Git HEAD 当作完整现场。
- 记录授权来源、执行者、影响范围、验证证据、遗留问题、可回滚到的阶段、具体恢复步骤及恢复边界。代码回退与数据恢复分别记录，不得用回退镜像代替恢复数据。
- 已完成记录保留历史；后续修正或回滚新增关联记录，不覆盖旧操作结论。文档中仅记录脱敏结果和受限文件路径，不写凭据、完整业务数据或私有运行配置。
- 备份主体统一放 `backups/apps/maijie-mall/` 对应新盘，写入前核实 UUID `b6a8a116-d267-4755-b300-758729d7750b`、XFS、`/dev/sda`；台账不能替代备份。记录规则不额外授权部署、删除或跨应用操作。

- Keep routine implementation changes inside `apps/maijie-mall/`.
- Integrate with other Apps only through documented APIs. Do not import their internals or connect to their databases.
- Do not modify root `compose.yaml`, `docker/gateway/nginx.conf`, `apps/auth/`, or `apps/portal/` for this App.
- Declare this App's services, routes, networks, volumes, and Secret mounts in `app.manifest.yaml`.
- After changing Django models, run `makemigrations` and commit the generated migration files with the model changes.
- Package handoff with `python3 scripts/package_app.py maijie-mall --base TASK_BASE_TAG_OR_COMMIT`, replacing the placeholder with the exact tag or commit assigned by the platform owner; never send local Secret, database, upload, cache or build directories.
- Changes outside this App require an explicit platform-level reason and user approval.

- 对应已有功能删除，如果非强制要求保留代码，对应的代码都要进行删除，避免冗余代码存在。
- 对于新增功能，尽量使用已有的代码和方法，避免重复造轮子。

- 对于部署更改的时候，对于所有的未应用的更改都要一齐发布部署
