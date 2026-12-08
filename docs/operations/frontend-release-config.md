# 生产前端构建防漏配置

2026-11-17 的登录故障来自隔离构建没有读取生产公开参数。后端配置正常、容器健康并不能证明前端编译结果正确。前端环境变量在打包时写进 JavaScript，容器重启无法补回。因此生产流程同时检查配置来源和实际生成的页面。

## 日常操作

正常发布继续使用现有入口，仍需遵守用户的预览、正式发布授权及新盘备份要求：

```bash
scripts/app-deploy.sh auth server.env.docker
```

Shell 和 PowerShell 的 `app-deploy` 入口对包含 `<app-id>-frontend` 的应用自动执行配置预检，纯后端应用保持原流程：

1. 按指定环境文件解析 Compose，拒绝未解析占位符、敏感字段以及已声明却为空的钉钉企业 ID；Auth 额外检查应用 ID、前后端一致性和开发登录关闭状态。
2. 再对照调用者 Shell 的实际解析结果；同名变量造成前端参数、Auth 后端登录参数或目标镜像不一致时直接失败。日志只显示变量名，不显示值。
3. Auth 构建镜像后，创建一个不启动、不接生产网络的临时容器，提取镜像内的静态文件，验证无查询参数的手机免登、电脑钉钉免登、网页扫码和过期会话恢复。
4. 只有候选检查成功才启动新版应用。配置预检失败时直接退出；构建或候选检查失败时只恢复镜像标签，不重建、停止或删除正在运行的容器，也不改写运行配置。实际尝试启动新版之后失败，才执行容器恢复；集成配置已切换时恢复原运行配置。

候选浏览器检查模拟钉钉 SDK 和所有业务 API，不提交真实授权码、不修改生产数据。它验证真实编译结果是否正确使用配置；正式发布后仍需检查公网实际版本、服务健康和实际设备登录。

## 隔离构建

对已审定的隔离源码包构建时，从平台根目录调用统一入口，不自行拼接环境变量：

```bash
python3 scripts/frontend-release.py build \
  --app auth \
  --env-file server.env.docker \
  --source-root /绝对路径/隔离源码根目录 \
  --out-dir /绝对路径/候选产物目录
```

`--source-root` 内应具有 `apps/auth/frontend`、共享 packages/scripts 及已安装的依赖。生产配置取自运行该命令的平台根目录和指定环境文件，不从隔离源码目录读取。`--compose-file` 可以指定已生成的暂存 `compose.apps.yaml`，默认读取当前 `.runtime/compose.apps.yaml`；此工具不会生成/切换运行配置或发布服务。

构建过程：

- 用过滤过的环境调用 Compose，消除调用者 Shell 的业务配置覆盖。
- 仅将目标服务清单中声明的 `VITE_*` 公开参数传给 npm，明确空值也保留；不传后端 Secret、测试登录目标、预览模式或其他 Shell 参数。
- 拒绝生产源码中的 `.env`、`.env.local`、`.env.production`、`.env.production.local`，避免未声明参数偷偷被 Vite 读取。仅供预览的 `.env.development.local` 不用于生产构建。
- Auth 构建完成后立即验证生成的网页，验证失败返回非零状态。该命令只构建和检查，不部署。

其他平台前端可使用相同 `build --app <id>` 入口统一载入已声明参数。已声明的钉钉企业 ID 要求非空，空 API 地址仍允许使用同源请求；不能把所有可选参数都强制设为必填。目前候选镜像浏览器自动门禁只接入 Auth，其他业务应用仍需自己的关键流程验收。

## 自定义发布的强制检查

配置预检不改线上服务：

```bash
python3 scripts/frontend-release.py check --app auth --env-file server.env.docker
```

检查 Compose 指向的候选镜像：

```bash
python3 scripts/frontend-release.py verify-image --app auth --env-file server.env.docker \
  --compose-file /绝对路径/候选/compose.apps.yaml
```

检查尚未封装成镜像的静态产物：

```bash
python3 scripts/frontend-release.py verify-dist --app auth --env-file server.env.docker \
  --dist /绝对路径/候选产物目录
```

不要因检查失败改用旧脚本、删除校验、把 ID 写死到页面、在测试 URL 填 corpId 或用健康检查代替登录验收。先查明配置或页面问题，再重新构建。旧临时脚本不作为发布入口。

## 依赖与 CI

生产候选检查需要 Node、Auth 前端依赖和 Playwright Chromium；缺依赖时失败，不能跳过检查。当前服务器已经安装。新机器可使用与 CI 相同的固定版本安装：

```bash
npm install --prefix .codex-artifacts --no-save --package-lock=false playwright@1.55.0
.codex-artifacts/node_modules/.bin/playwright install chromium
```

GitHub Actions 的 Auth 构建使用显式虚拟客户端/企业 ID，随后测试真实 dist；不需要上传生产参数或 Secret。单元测试覆盖缺参、占位符、前后端不一致、Shell 覆盖、敏感字段混入、隐式环境文件，以及候选验证失败后的清理。

代码入口：`platform_runtime/frontend_release.py`、`scripts/frontend-release.py`；Auth 内层构建校验位于 `apps/auth/frontend/scripts/login-build-config.mjs`。仓库 `AGENTS.md` 指向本文，便于后续 AI 使用统一命令。

本次本机验证：27 项构建配置、环境过滤及部署脚本测试通过，包含模拟配置/构建/候选检查失败时旧容器保持运行，以及上线后失败仍正常回滚；当前 22 个前端应用的真实生产配置预检通过。真实 Compose 检查能够拒绝故意注入的 Shell corpId；统一入口完成隔离源码构建并通过 4 个登录场景；从当前生产镜像提取的网页也通过相同检查。平台 23 个应用清单检查通过（跳过 Secret 文件检查）。本机没有 PowerShell，Windows 入口完成同步和静态接线测试，其实际解析与运行留给 Windows CI；GitHub 工作流本次仅修改配置，未在远端触发运行。

反向验证：将今天发生故障的原始静态产物送入 `verify-dist`，命令返回失败并明确禁止发布。日志在 `.codex-artifacts/auth-login-fix-20261117/known-bad-image-rejected.log`；正向镜像及统一构建记录分别为同目录 `release-gate-verification.log`、`unified-build-check.log`。

这些检查可以阻止常规流程中的遗漏，不能限制拥有服务器完全操作权限的程序故意绕开发布入口。进一步的强制边界是让日常 AI 开发账号只构建候选包，由独立发布账号或 CI 持有生产 Docker 权限；账号拆分会改变现有运维方式，需要单独安排。
