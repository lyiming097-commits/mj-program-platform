# 工程与操作

## 开发边界

- 新 App 使用 `scripts/appctl.py` / `platform_runtime` 正式脚手架；先读 `ai写代码前必读/标准App开发规范/README.md`，需要命令时读同目录 `脚手架命令与影响范围.md`，需要环境/迁移/交付时读 `开发与部署流程.md` 和 `基础目录结构.md`。
- 默认只改目标 `apps/<app-id>/`。App 的服务、路由、网络、卷、Secret 挂载由 `app.manifest.yaml` 声明，不手改根 Compose、网关、Auth 或 Portal 接入新 App。
- 用户明确要求平台规范、共享组件或脚手架工作时，可在该范围更新平台文件，不重新索要已给出的授权。评审/诊断只读，不据此部署或修改其他系统。
- 禁止跨 App 引入业务内部源码、直连其他 App 数据库；只经正式 API。共享能力放 `packages/`。
- 不传 Secret、数据库、上传文件、缓存、node_modules、dist；不读取/输出无关凭据。开发环境用 `local.env.docker`，服务端用 `server.env.docker`，不能混用。

## 统一预览与正式发布

- 用户约定：预览就是真实业务页面。统一预览加载当前工作区前端，已有真实后端 API 直接接入，保留真实登录、权限和操作审计，业务操作真实生效。暂缺的接口按真实接口契约开发，等用户部署所需后端后即可操作。前端热预览不替换已部署的正式前端；前后端正式发布仍按用户授权执行，不能把“修改预览前端”擅自改成“业务数据模拟”。
- 未经用户明确要求，不得为用户使用的预览页面增加浏览器内存、localStorage 或其他模拟适配器来替代真实保存、审批、发布及配置接口，也不得在接口失败或尚未上线时回退到模拟成功。后端尚不支持的能力应明确显示不可用并保留输入，不能假报“已保存”。自动化测试可使用隔离数据库或 mock，但不能把测试模拟接入用户的统一预览入口。
- 所需后端能力已按发布流程上线后，当前预览入口应直接读取、保存真实配置并使用真实业务流程；不得因预览标记继续禁用已上线能力或保留模拟分支，无需用户退出预览、切换入口或另设模拟配置。交付时同时核对正式入口和当前预览入口。此规则不授权自动发布后端或用真实账号写生产数据做测试。

## 单一模板源

`apps/starter-app/frontend/src` 是前端蓝本，`platform_runtime/scaffold.py` 会复制全部源码并替换 App ID、名称和 `starter-` 前缀。新 token、组件、composable 放这里即可生成；不要把全套应用再复制进 skill 的 assets。

生成器有自己的 AGENTS/README 和依赖锁模板，修改模板要求时同步其入口。生成 App 的 src 不直接引用 starter 源码，不依赖本机绝对路径或个人 skill 安装路径。Docker 继续复制共享 platform-ui。

后端使用模板模型、组织客户端、权限和示例 API 蓝本；模型变化必须提交迁移。不要只改备用字符串导致实际生成结果无变化。独立临时目录生成 App 验证，不注册测试 App 到正式平台。

## 验证与交付

- 前端安装沿用 lockfile，`npm --prefix apps/<app-id>/frontend run build`。
- Django 使用目标 App 虚拟环境，运行 check、相关测试；模型变更额外 `makemigrations --check --dry-run`。内存 SQLite 检查不是生产 PostgreSQL 迁移验收。
- 平台静态检查可用 `python3 scripts/appctl.py check --skip-secrets`，明确这是未校验本机 Secret 的结果。
- 打包遵守真实基线：`python3 scripts/package_app.py <app-id> --base <用户分配的 tag/commit>`，不能编造基线或自行囊括别人的变更。
- 部署、迁移真实数据库、发送消息等只在任务授权范围内执行。生成 skill 或修改模板本身不等于部署授权。
