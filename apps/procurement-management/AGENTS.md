# App Development Rules

These rules apply to `apps/procurement-management/`.

- First read `../../skills/mj-platform-standards/SKILL.md` and its task-specific references. Reuse the generated template controls, permission layout, tokens and navigation guards when building real features.
- Keep routine implementation changes inside `apps/procurement-management/`.
- Integrate with other Apps only through documented APIs. Do not import their internals or connect to their databases.
- Do not modify root `compose.yaml`, `docker/gateway/nginx.conf`, `apps/auth/`, or `apps/portal/` for this App.
- Declare this App's services, routes, networks, volumes, and Secret mounts in `app.manifest.yaml`.
- Record details must use the shared `PlatformDetailDrawer` and keep the drawer presentation as the default. Use a full-page detail only when the App explicitly documents that exception.
- Custom Vue backdrops must use `v-backdrop-dismiss` from `@platform-ui/backdrop-dismiss.js`. Dismiss only after the same pointer presses and releases on the backdrop; never close with bare `@click.self` or `pointerup`. Keep existing unsaved-change and busy-state guards.
- After changing Django models, run `makemigrations` and commit the generated migration files with the model changes.
- Package handoff with `python3 scripts/package_app.py procurement-management --base TASK_BASE_TAG_OR_COMMIT` (Windows: `py -3 scripts/package_app.py procurement-management --base TASK_BASE_TAG_OR_COMMIT`), replacing the placeholder with the exact tag or commit assigned by the platform owner; never send local Secret, database, upload, cache or build directories.
- Changes outside this App require an explicit platform-level reason and user approval.

## 移动端与桌面端管理规范

- 不开发以及维护移动端

## 部署发布规范
- 对于部署或者发布更改的时候，对于所有的未应用的更改都要一齐发布部署

## 问题排查规范
- 当我让你排查问题的时候，不用直接修改代码，仅仅先做排查，排查完之后再给出修改方案，等我确认之后再进行修改。

## 增加删除管理规范

- 对于某些功能的移除，不仅仅是前端的入口代码移除，相应的逻辑以及后端的代码也要进行移除，避免冗余代码存在。
- 每次删除功能须同时核对前后端调用链，删除专用组件、请求方法、路由、视图、服务、校验及废弃测试；仍由其他桌面页面或既有对外接口使用的共用能力保留并注明用途，不连带删除真实业务或历史审计数据。
- 对于新增功能，尽量使用已有的代码和方法，避免重复造轮子。

## 技术债务管理规范

开发过程中允许根据实际情况采用临时实现方案，但不允许静默遗留技术债务。

### 开发阶段
1. 优先满足当前需求，不进行无必要的过度设计。
2. 如果为了快速交付而省略测试、文档、架构优化或其他工程工作，必须识别并记录。
3. 不得将安全性、数据完整性和核心业务正确性作为可以随意延期的事项。

### 开发完成后
必须输出以下内容：
- 本次实现的功能。
- 尚未完成的工作。
- 本次产生的技术债务。
- 暂时采用的妥协方案及原因。
- 潜在风险和后续建议。
- 建议优先级。

### 技术债务记录
将确认需要后续处理的事项记录到项目根目录的 `TECHNICAL_DEBT.md`。

每条记录必须包含：
- 编号
- 所属模块
- 问题描述
- 暂缓处理的原因
- 潜在影响
- 后续解决方案
- 优先级
- 当前状态

如果没有产生新的技术债务，也应明确说明。
