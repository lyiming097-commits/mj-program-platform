> 2026-11-23 开发更新：内部项目现已支持提议，原先“禁止内部提议”的段落为历史限制；当前接口和权限以 [内部项目提议](internal-project-proposals.md) 为准。本轮未发布生产。

# 内部原型管理（部门范围）

> 当前开发源码已支持多部门，详见源工程 `/usr/local/mj_prototype_proposal/docs/项目与学校开放/可见范围与学校/内部原型多部门归属.md`；生产现已发布 `multi-departments-20261104-080531`，源工程 `/usr/local/mj_prototype_proposal/docs/项目与学校开放/可见范围与学校/内部原型多部门生产发布.md` 记录本次发布；本页保留首次单部门实现背景。

2026-11-04 已发布生产版本 `internal-departments-20261104-044015`；生产说明见源工程 `/usr/local/mj_prototype_proposal/docs/项目与学校开放/可见范围与学校/内部原型管理生产发布记录.md`。

桌面原入口更名“校方原型管理”，新增 `/prototype-management/internal-prototypes/`。部门成员自动只读，独立于应用查看角色；已有查看/编辑仍受部门范围约束，管理者看全部。只有自动能力时默认进入内部页，学校、提议、结构树和管理入口不因自动能力开放。手机保持学校项目界面。

业务、版本和附件仍存学校源服务；本 App 新增 `/api/prototype-management/internal-prototypes/` BFF，沿用平台会话及服务凭据。自动 GET 白名单和源端项目范围检查共同限制学校数据、草稿、回收站及写操作。部门目录使用现有 Auth 组织接口，并检查 orgRevision；不会修改 Auth、Portal、共享包或网关。项目结构树关联在内部保留，自动成员无该能力，写入锁内复核源访问。旧内部原型模块继续返回 410，不作为新数据源。

源工程文档 `/usr/local/mj_prototype_proposal/docs/历史归档/内部原型单部门实现.md` 包含接口、权限矩阵、迁移和发布兼容要求，`/usr/local/mj_prototype_proposal/docs/项目与学校开放/可见范围与学校/内部原型部门范围验收记录.md` 记录隔离验收。本 App 无新增迁移；源新增 `projects.0006_internal_project_departments`。生产已应用，既有项目和附件核对保留。

开发 `http://172.16.100.21:5197/prototype-management/internal-prototypes/`，独立开发端 `http://172.16.100.21:5173/#/internal-projects`。两端 Vite 使用源工程 `scripts/start_development.py`；内部业务 API 固定开发 8004，不回退生产。平台统一前端预览仍连接生产 API，现已支持新后端；业务验收继续在隔离开发环境完成。正式入口 `/prototype-management/internal-prototypes/` 已可用。
