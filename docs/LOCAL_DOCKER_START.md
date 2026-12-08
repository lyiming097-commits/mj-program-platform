# 本地 Docker 启动指南

适用场景：新电脑刚 `git clone` 项目，或者本地还没有 `local.env.docker`。

本地版和生产版使用同一套源码，但不是同一套运行数据。本地只使用 `local.env.docker`、本地 Secret 和本地 Docker volumes；不要索取或复制服务器的 `server.env.docker`、`secrets/`、数据库备份和生产上传文件。

开始前安装 Git、Python 3、Docker Desktop（Windows/macOS）或 Docker Engine（Linux），并确认 `docker compose version` 可用。需要在宿主机执行前端验收时还要安装 Node.js 22；只启动平台时不要求宿主机安装 npm 依赖。

## 1. 拉取项目

如果还没有项目代码：

```cmd
cd /d "%USERPROFILE%\Desktop"
git clone https://github.com/lyiming097-commits/mj-program-platform.git
cd mj-program-platform
```

如果已经有项目代码：

```cmd
cd /d "%USERPROFILE%\Desktop\mj-program-platform"
git pull --ff-only origin main
```

多人协作时，平台负责人会给出明确的基准 tag 或 commit，例如：

```cmd
git fetch origin --tags
git switch -c app/inventory app-sdk-v1
```

不要只口头说“最新版”。App 包会记录来源 Git HEAD，平台负责人要用它判断开发者是否基于约定公版。

## 2. 创建本地配置文件

```cmd
copy local.env.docker.example local.env.docker
notepad local.env.docker
```

本地默认已经配置：

```env
AUTH_DEV_LOGIN_ENABLED=1
VITE_AUTH_DEV_LOGIN=1
AUTH_DEV_LOGIN_NAME=本地测试
FULL_ACCESS_USER_IDS=local_test
```

如果只是本地看页面和功能是否完整，可以保持 `local_test` 不改。

密码、数据库口令和签名密钥不再写入该文件。首次启动会在 `secrets/apps/` 下自动生成独立 Secret，该目录不会提交到 Git。

## 3. 启动本地 Docker

```cmd
powershell -ExecutionPolicy Bypass -File .\scripts\docker-up.ps1 local.env.docker
```

启动完成后访问：

```text
http://localhost:8080
```

如果当前任务分支已经包含 `inventory`，并且该 App 已在本机部署，还可以访问：

```text
http://localhost:8080/inventory/
```

目录已经存在时不要再次创建同名 App，直接修改 `apps/inventory/`。新 App 通常要按第 8 节先在自己的任务分支生成，再部署到本机；未完成的空骨架不应提前进入生产 `main`。

## 4. 查看状态

```cmd
powershell -ExecutionPolicy Bypass -File .\scripts\compose.ps1 --env-file local.env.docker ps
```

## 5. 查看日志

```cmd
powershell -ExecutionPolicy Bypass -File .\scripts\compose.ps1 --env-file local.env.docker logs -f gateway auth-backend auth-frontend
```

查看全部日志：

```cmd
powershell -ExecutionPolicy Bypass -File .\scripts\compose.ps1 --env-file local.env.docker logs -f
```

## 6. 停止服务

```cmd
powershell -ExecutionPolicy Bypass -File .\scripts\docker-down.ps1 local.env.docker
```

不要把 `down -v` 当普通停止命令。`-v` 会删除 PostgreSQL volume，Auth 里的部门、员工、交接、账号状态都会一起没掉。

## 7. 只重建某个服务

例如只重建认证后端：

```cmd
powershell -ExecutionPolicy Bypass -File .\scripts\compose.ps1 --env-file local.env.docker up -d --build auth-backend
```

例如只重建认证前端：

```cmd
powershell -ExecutionPolicy Bypass -File .\scripts\compose.ps1 --env-file local.env.docker up -d --build auth-frontend
```

开发业务 App 时，推荐让部署脚本只重建并接入该 App。例如：

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\app-deploy.ps1 `
  -AppId inventory `
  -EnvFileName local.env.docker
```

Linux：

```bash
bash scripts/app-deploy.sh inventory local.env.docker
```

macOS 需要先安装 PowerShell 7，再运行跨平台 PowerShell 部署脚本：

```bash
pwsh -File ./scripts/app-deploy.ps1 -AppId inventory -EnvFileName local.env.docker
```

macOS 不要运行 `app-deploy.sh`；它使用 Linux 的 Bash、`flock` 和 `timeout` 能力。

`app-deploy` 会重新构建该 App，并刷新 Auth、Gateway 和 Portal 的登记；不会重建其他业务 App。

## 8. 需要自己创建一个新 App 时

多人合作时，平台负责人只分配唯一 App ID 和明确的 Git commit/tag，不把未完成的空骨架提前合入生产 `main`。开发者从该基准创建任务分支后，在自己的电脑生成骨架。

Windows PowerShell：

```powershell
py -3 scripts/new_app.py inventory `
  --name "库存管理" `
  --description "库存和出入库管理" `
  --no-deploy `
  --yes
```

Linux 或 macOS：

```bash
python3 scripts/new_app.py inventory \
  --name "库存管理" \
  --description "库存和出入库管理" \
  --no-deploy \
  --yes
```

只想创建后立刻部署到本地时，必须明确写本地环境文件：

Windows PowerShell：

```powershell
py -3 scripts/new_app.py inventory `
  --name "库存管理" `
  --env-file local.env.docker `
  --deploy `
  --yes
```

Linux 或 macOS：

```bash
python3 scripts/new_app.py inventory \
  --name "库存管理" \
  --env-file local.env.docker \
  --deploy \
  --yes
```

macOS 的自动部署要求已安装 `pwsh`。

不带 `--env-file` 的部署默认值是 `server.env.docker`，开发者电脑不要依赖这个默认值。

## 9. 交付自己的 App

开发者只修改分配的目录：

```text
apps/inventory/
```

先确认修改范围并完成测试，再从仓库根目录打包：

```powershell
git status --short
py -3 scripts/appctl.py check --skip-secrets
py -3 scripts/package_app.py inventory --base app-sdk-v1
```

Linux 或 macOS 使用：

```bash
git status --short
python3 scripts/appctl.py check --skip-secrets
python3 scripts/package_app.py inventory --base app-sdk-v1
```

把 `app-sdk-v1` 换成平台负责人实际指定的 tag 或完整 commit；如果负责人明确要求基于当前远端主线，则先 `git fetch origin`，再写 `--base origin/main`。打包器会同时检查基准以来、已暂存、未暂存和未跟踪的变化；`apps/inventory/` 以外有任何改动都会拒绝打包。

标准产物是 `export/inventory.app.zip`。只把这个包、命令打印的 SHA-256、基准 commit/tag、版本说明和测试结果交给平台负责人。不要用资源管理器手工压缩，因为标准包还包含逐文件哈希、可信来源和共享平台依赖指纹。

Django migration 必须在宿主源码目录生成。直接运行 `manage.py` 前，应按协作手册在 `.local/venvs/inventory/` 创建 App 独立虚拟环境并安装 `backend/requirements.txt`；临时容器里生成的 migration 不会自动回写宿主文件。

完整协作、服务器验包、IPAM 重分配、数据库备份与回滚说明见 [App 协作开发与交付手册](./APP_COLLABORATION.md)。

## PowerShell 方式

```powershell
Set-Location "$HOME\Desktop\mj-program-platform"
Copy-Item local.env.docker.example local.env.docker
notepad local.env.docker
powershell -ExecutionPolicy Bypass -File .\scripts\docker-up.ps1 local.env.docker
```

停止：

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\docker-down.ps1 local.env.docker
```

## 备份 Auth 数据库

Git 只能恢复代码，不能恢复 PostgreSQL 里的组织、员工、账号状态。同步通讯录、升级或部署前建议先备份 Auth 数据库。

CMD / PowerShell:

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\backup-auth-db.ps1 local.env.docker
```

Linux 或 macOS：

```bash
bash scripts/backup-auth-db.sh local.env.docker
```

备份文件会生成到 `backups/`，例如 `backups/auth-db-20260716-153000.dump`。

恢复是破坏性操作，只在确认要回滚数据库时执行：

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\restore-auth-db.ps1 -EnvFileName local.env.docker -BackupFile .\backups\auth-db-20260716-153000.dump -ConfirmRestore
```

```bash
CONFIRM_RESTORE=1 bash scripts/restore-auth-db.sh local.env.docker backups/auth-db-20260716-153000.dump
```

## 注意

- `local.env.docker` 是本地私有配置，不提交 Git。
- 本地走白名单直登，不需要钉钉回调。
- 服务器不要用 `local.env.docker`，服务器使用 `server.env.docker`。
- 本地测试数据、Secret、Docker volume、上传文件和备份都不属于 App 交付物。
- Docker 容器不是可信代码沙箱；收到别人的 App 时仍要审查 Dockerfile、依赖和 migration，并先在隔离环境测试。
