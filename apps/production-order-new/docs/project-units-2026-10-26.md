# 项目单位与类型（2026-10-26）

项目列表、新建、编辑和详情同步移除项目简称。项目类型提供「产品销售」「项目销售」两项，允许留空；旧自由文本类型不猜测映射，可原样保留或改选。旧简称只保留数据库历史字段以兼容回退，不再参与接口响应、保存和搜索。

终端用户（使用单位）、新增合同单位和经销商统一支持「工商查询 / 自拟」。本次按平台 Auth 统一工商企业查询接口实现；商城现有客户录入为手填，未发现可复用的商城企业查询接口。三处单位都是项目资料，不影响 CRM，也不等同于本项目绑定的合同记录。

## 输入与接口

- 三处单位名称最长 255 字；自拟直接填写名称，切换或改名会清除旧工商代码。旧终端用户名称保留为自拟资料。
- 工商查询输入名称或信用代码（最多 200 字），显式点击查询或下一页才调用 Auth `/api/internal/business-registry/search`。没有输入自动查询、预加载或自动翻页。查询编号兼容内网 HTTP（没有 `crypto.randomUUID` 时使用 `getRandomValues` 生成 UUID v4）。
- 本应用接口为 `POST /projects/company-search` 和 `POST /projects/company-query`，后者只读取原查询结果；仅有项目维护岗位的当前有效身份可查询。后端附加自身服务密钥和当前登录 token，浏览器不能指定操作者或内部凭据。
- 每次新查询使用 UUID，超时/处理中保留原 UUID；重试保持原条件，读取状态不发起新付费查询。切换字段填写方式、修改查询词或卸载组件后，迟到结果不会覆盖当前输入。
- 后端使用 5 秒连接、40 秒响应超时，不跟随重定向、不自动重试。浏览器 50 秒超时；认证刷新重试沿用原请求 UUID。
- 返回仅有名称、信用代码和应用签名的选择凭证；签名绑定实际操作者和有效用户，24 小时有效。保存时校验名称/代码/身份一致，客户端不能伪造工商来源；已保存且未变化的快照无需重新查询。
- 读写项目通过 `endUserProfile`、`contractUnitProfile`、`dealerProfile` 保存 `{source, companyName, creditNo}`，查询新选择另带 `selectionToken`。读取仍提供三个名称字段便于列表和搜索，选择凭证不持久化。
- 迁移 `0047_project_unit_profiles` 新增 `contract_unit`、`dealer`、`unit_profiles`，为增量兼容迁移。保存和关联仍校验权限与 `updatedAt`，三处单位不扩大可见范围。

## 验证

- PostgreSQL 后端全量 439 项通过（162.828 秒）；项目/单位专项 27 项通过，包括类型约束、历史保留、简称不再展示/搜索、三处单位往返与清空、来源校验、签名伪造/过期/身份隔离、查询权限/分页/状态、超时和敏感错误隔离。
- 1440×900 项目浏览器回归通过：禁用 `crypto.randomUUID` 模拟内网 HTTP 限制，验证 UUID v4 生成、两项类型、三处单位、查询不随输入触发、超时原 UUID 重试、处理中结果读取、下一页显式查询、键盘选择、迟到结果隔离、自拟、回显和清空。原有列表固定列/表头、横向拖动、分页、人员、关联商机/合同、附件、权限和草稿保护一并通过。
- 商机浏览器回归及工作区保存回归通过。
- 构建、迁移差异检查、平台 19 个 manifest 检查（跳过 Secret 文件）及 `git diff --check` 通过。保留已有构建大包提示。
- 浏览器业务 API 使用隔离 mock；真实服务只调用 Auth 企业缓存精确查询进行连通性验证，返回 200，没有发起实际付费企业搜索或修改生产业务记录。
- 本地截图 `/tmp/mj-project-units/`，日志 `.local/test-envs/production-order-new/project-units-*.log`。

## 部署

- 后端及前端已更新，维护进程运行；前后端健康检查通过，网关 live/ready 均为 200。
- `0047_project_unit_profiles` 已执行，未登录项目及新企业查询接口均返回 401。部署容器访问 Auth 企业缓存接口为 200。
- 数据库、旧镜像、前端资源及现有合同附件备份：`backups/apps/production-order-new/project-units.fNAOKD/`；数据库归档经 `pg_restore --list` 校验，613 行 TOC。增量字段兼容旧镜像，回退不需覆盖业务数据。
- HTTP 浏览器兼容补充发布仅更新前端，前端备份 `backups/apps/production-order-new/project-units-http.X1me0D/`。
- 本地与后端容器全部 15 个 Python 包版本一致。
- 正式入口 `http://127.0.0.1:18080/production-order-new/` 的实际静态资源通过项目浏览器全流程回归（业务 API 隔离 mock），包括禁用 `crypto.randomUUID` 的 HTTP 兼容场景；截图 `/tmp/mj-project-units-deployed/`。临时测试 PostgreSQL 与本地预览进程已停止。
