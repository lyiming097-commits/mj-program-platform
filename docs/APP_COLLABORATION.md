# App 协作开发与交付手册

本文说明一条完整、可重复的协作流程：开发者从中央 Git 仓库取得公版，在自己的电脑开发，最后只交付一个 App 压缩包；平台负责人验收后，把它安装或更新到服务器。

开发环境基线为 Python 3.11 至 3.14、Node.js 22 LTS 和随附 npm；生产 App 后端镜像使用 Python 3.11。Windows Secret 应放在支持持久 DACL 的本地 NTFS 文件系统，平台会把 Secret 目录和文件的 ACL 限制为所有者、`SYSTEM`、本机 `Administrators`，不会用 `--skip-secrets` 代替权限验证。

这里的“只交 App”是指只交源码和声明，不是把开发者电脑上的容器搬到服务器。开发者的 Secret、本地数据库、测试数据、缓存和上传文件都不得随包交付。服务器使用自己的环境文件、Secret、数据库卷和正式登录配置重新构建。

## 1. 三个角色和四类东西

| 角色 | 负责什么 | 不应该做什么 |
| --- | --- | --- |
| 平台负责人 | 发布公版、预留 App ID、验收、备份、安装、部署、回写 Git | 不直接运行未经审查的第三方代码 |
| App 开发者 | 基于指定公版，只修改分配的 `apps/<app-id>/`，本地测试并打包 | 不修改平台、Auth、Portal 或其他 App |
| 生产服务器 | 使用生产配置重新生成 Secret、数据库和容器 | 不接收开发者的 `.env`、Secret 或本地数据库 |

一次交付会涉及四类东西：

```text
中央 Git 公版        可追溯的完整平台源码和已占用资源
apps/<app-id>/       App 源码和 app.manifest.yaml
<app-id>.app.zip     package_app.py 生成的可校验交付包
服务器私有运行数据   server.env.docker、secrets/、Docker volumes、上传文件
```

只有前两类进入 Git。交付给平台负责人的标准产物是第三类。第四类永远留在对应机器上。

当前工具已经自动完成和仍需人工完成的边界如下：

| 当前已自动化 | 当前仍由人负责 |
| --- | --- |
| 标准骨架、Manifest/路由/资源冲突校验 | 需求、App ID 和中央基准分配 |
| 干净打包、逐文件哈希、大小与文件类型限制 | 判断业务代码、依赖和 migration 是否可信 |
| 安全解压、独立 ZIP 哈希核对、平台协议版本校验 | 在隔离机器执行构建、测试和人工验收 |
| 新 App IPAM 重分配、旧 App IPAM 保留 | 判断网络是否与公司/VPN 的现实规划冲突 |
| 替换部署前 PostgreSQL 备份、源码与容器失败恢复 | 验证备份可恢复，以及必要时决定数据库恢复 |
| 安装回执和旧源码留档 | 生产验收后提交 Git、打 tag 并通知开发者 |

不存在一个命令能自动证明第三方代码“安全”。`import_app.py` 的默认验包不会执行代码；真正的 Docker 构建、测试、migration 和启动必须等人工审查及隔离验收完成后再做。

## 2. 先发布一个中央基准

多人开始之前，中央仓库必须有一个所有人都能取得的、已经测试过的提交。平台负责人应完成：

这里的“公版”是团队共同基线，不等于必须把 GitHub 仓库设成互联网公开。含有公司业务实现时，建议使用私有仓库，只给开发者最低所需的只读/开发权限；任何已经提交进 Git 历史的 Secret 都应视为泄露并立即轮换。

```bash
git status --short
python3 -m unittest discover -s platform_runtime/tests -v
python3 scripts/appctl.py check --skip-secrets
# 根据 git status 逐个 git add 已核对的文件
git diff --cached --check
git commit -m "release app development baseline"
git push origin main
git tag app-sdk-v1
git push origin app-sdk-v1
```

运行 `git diff --cached --check` 前，平台负责人应根据 `git status` 逐个 `git add` 已核对的公版文件，再用 `git diff --cached` 检查暂存的实际内容。不能为了省事执行不经检查的全目录提交，更不能把服务器的 `server.env.docker`、`secrets/`、`.runtime/`、数据库备份或其他本地数据一起提交。

平台负责人随后把以下四项写进开发任务：

```text
App ID: inventory
显示名称: 库存管理
基准版本: app-sdk-v1（或完整 Git commit）
允许修改范围: apps/inventory/
验收要求: 页面、API、权限、migration、测试和交付日期
```

分支名只是方便识别，不能代替 commit 或 tag。开发者和平台负责人必须能指向同一个基准提交。

## 3. 统一预留 App ID，骨架留在任务分支

平台负责人先在任务单或受控登记表中分配唯一 App ID、显示名称和基准 commit/tag；不能让多人各自猜名字。不要把未完成的空骨架先合进生产服务器跟随的 `main`：骨架默认有可见入口和容器声明，进入 `main` 后下一次平台刷新就可能提前出现无法访问的死入口。

开发者从指定基准创建任务分支后，在自己的电脑生成骨架：

```bash
python3 scripts/new_app.py inventory \
  --name "库存管理" \
  --description "库存和出入库管理" \
  --env-file local.env.docker \
  --no-deploy \
  --yes
```

Windows PowerShell 使用同一组参数，但入口和续行符不同：

```powershell
py -3 scripts/new_app.py inventory `
  --name "库存管理" `
  --description "库存和出入库管理" `
  --env-file local.env.docker `
  --no-deploy `
  --yes
```

生成后先检查：

```bash
python3 scripts/appctl.py check --skip-secrets
git status --short -- apps/inventory
git add -N apps/inventory
git diff -- apps/inventory
```

生成结果里显示的后续部署命令默认使用 `local.env.docker`；这是开发者本机配置。只有在中央服务器上由平台负责人操作时，才显式传入 `--env-file server.env.docker` 或直接使用后文的安全导入流程。生成结果里的 `TASK_BASE_TAG_OR_COMMIT` 也不是可直接照抄的固定值，打包时必须替换成任务单分配的基准。

开发者可把 App 提交到自己的任务分支用于协作和留痕，但验收前不合并到生产 `main`。平台负责人最终从交付包安装，导入器按服务器中央现状重新分配网络 IPAM；生产验收成功后，才把服务器实际的 `apps/inventory/` 提交回 `main`。

脚手架生成的本地 Secret 位于 `secrets/apps/inventory/`，不提交、不交付。开发者和服务器各自生成自己的 Secret。

## 4. 开发者取得公版

### Windows

先安装 Git、Python 3、Docker Desktop，并确认 Docker Desktop 使用 Compose v2。

```powershell
git clone https://github.com/EpiphaniesBorn/mj_program_platform.git
cd mj_program_platform
git switch -c app/inventory app-sdk-v1
Copy-Item local.env.docker.example local.env.docker
powershell -ExecutionPolicy Bypass -File .\scripts\docker-up.ps1 local.env.docker
```

如果平台负责人明确要求从远端 `main` 当前版本开始，而不是固定 tag：

```powershell
git fetch origin
git switch -c app/inventory origin/main
```

### Linux

```bash
git clone https://github.com/EpiphaniesBorn/mj_program_platform.git
cd mj_program_platform
git switch -c app/inventory app-sdk-v1
cp local.env.docker.example local.env.docker
bash scripts/docker-up.sh local.env.docker
```

### macOS

先安装 Git、Python 3、Docker Desktop 和 PowerShell 7。获取基准和初始化本地环境的命令与 Linux 相同：

```bash
git clone https://github.com/EpiphaniesBorn/mj_program_platform.git
cd mj_program_platform
git switch -c app/inventory app-sdk-v1
cp local.env.docker.example local.env.docker
bash scripts/docker-up.sh local.env.docker
```

macOS 的 App 部署由 `pwsh` 执行 `app-deploy.ps1`；不要把 Linux 的 `app-deploy.sh` 当成跨平台脚本。

本地访问地址通常是：

```text
平台：http://localhost:8080/
App：http://localhost:8080/inventory/
```

`local.env.docker` 默认允许 `local_test` 本地直登。生产使用 `server.env.docker` 和正式钉钉登录。两边代码可以相同，但配置、Secret、数据库 volume、测试数据和上传文件完全独立。

新 App 的基准通常还没有 `apps/inventory/`，开发者按上一节在任务分支生成。只有平台负责人给的是专用任务分支且其中已经包含骨架时，才不要再次运行 `new_app.py inventory`；该骨架同样不得提前合进生产 `main`。

## 5. 开发边界

开发者的日常改动只能出现在：

```text
apps/inventory/
```

每次准备交付前运行：

```bash
git status --short
git add -N apps/inventory
git diff -- apps/inventory
```

如果出现下面任何目录的改动，先停下来找平台负责人确认：

```text
compose.yaml
docker/
packages/
platform_runtime/
scripts/
apps/auth/
apps/portal/
其他 apps/<app-id>/
*.env.docker.example
```

确有平台公共能力缺失时，应该建立独立的“平台升级任务”，由平台维护者审查和发布新基准；不能把平台改动偷偷夹在 App 压缩包里。

App 自己的 `backend/Dockerfile`、`frontend/Dockerfile` 和 manifest `build` 定义也属于受保护的运行边界。普通业务依赖分别改 `requirements.txt`、`package.json` 和 `package-lock.json`，不需要改 Dockerfile。导入器默认要求这些运行文件与脚手架标准内容一致。

跨 App 协作只允许走已经公开的 HTTP API。App 不得导入其他 App 的 Python/JavaScript 内部文件，也不得连接其他 App 的 PostgreSQL。

### 并行开发和版本冲突

不同开发者分别负责 `apps/inventory/`、`apps/purchase/` 时可以并行，因为交付边界不同。同一个 App 不能让两个人各交一份完整文件夹后依次覆盖；`import_app --replace` 是整个目录的原子替换，不会做 Git 三方合并，后导入的人会把前一个人的源码版本整体替掉。

同一 App 必须指定一个集成人：两位开发者先在开发 Git 分支内合并、解决冲突、一起测试，再由集成人只打一个最终 ZIP。平台负责人不得在生产服务器上手工拼两个 ZIP。

开发期间中央 `main` 可能因其他 App 上线而前进。任务仍以约定的 `app-sdk-v1` 为来源；如果平台公共 API 或安全基准发生变化，平台负责人应明确要求重新基于新 commit 集成和全量复测，不能让开发者临交付时随手 `git pull` 后忽略冲突。

更新已有 App 前还要比较：包记录的来源基准、当前中央 Git 里的 App 版本、生产已安装版本。如果生产 App 已经包含比开发任务更新的改动，应停止覆盖并先在 Git 中合并。导入器验证结构和资源，不负责判断两份业务源码谁更新。

## 6. 数据库和依赖必须变成源码

### Django 模型

直接运行 `python manage.py` 的前提是这台电脑已经安装该 App 的 Python 依赖。每个 App 使用自己的虚拟环境，统一放在仓库根目录的 `.local/venvs/<app-id>/`；`.local/` 已从 Git、打包和 Docker 构建上下文排除。

Windows PowerShell，从仓库根目录执行：

```powershell
py -3 -m venv .\.local\venvs\inventory
$InventoryPython = (Resolve-Path .\.local\venvs\inventory\Scripts\python.exe).Path
& $InventoryPython -m pip install --upgrade pip
& $InventoryPython -m pip install -r .\apps\inventory\backend\requirements.txt
Push-Location .\apps\inventory\backend
& $InventoryPython manage.py makemigrations
& $InventoryPython manage.py makemigrations --check --dry-run
& $InventoryPython manage.py check
& $InventoryPython manage.py test
Pop-Location
```

Linux 或 macOS，从仓库根目录执行：

```bash
python3 -m venv .local/venvs/inventory
INVENTORY_PYTHON="$(pwd)/.local/venvs/inventory/bin/python"
"${INVENTORY_PYTHON}" -m pip install --upgrade pip
"${INVENTORY_PYTHON}" -m pip install -r apps/inventory/backend/requirements.txt
cd apps/inventory/backend
"${INVENTORY_PYTHON}" manage.py makemigrations
"${INVENTORY_PYTHON}" manage.py makemigrations --check --dry-run
"${INVENTORY_PYTHON}" manage.py check
"${INVENTORY_PYTHON}" manage.py test
cd ../../..
```

新生成的 `migrations/*.py` 必须出现在宿主机的 `apps/inventory/` 中并一起交付。不要只在没有源码挂载的临时容器里运行 `makemigrations`，因为容器删除后生成文件也会消失。服务器不会读取开发者的本地数据库来猜测表结构。

脚手架的宿主检查默认使用内存 SQLite，不会在源码目录生成数据库文件；它只用于生成 migration、系统检查和单元测试，不能代替 PostgreSQL migration 验收。实际 PostgreSQL migration 由本地 `app-deploy` 在 App 容器启动时执行；开发者随后用页面和 API 验证结果。若开发者显式配置了文件型 SQLite，打包器仍会拒绝把本地数据库交出去。

默认字典、基础配置等初始化数据应做成 data migration、fixture 或可重复执行的 Django 管理命令。真实业务数据不属于 App 源码包；确需迁移时，应走单独的加密数据迁移流程。

### Python 依赖

新增后端库必须写入该 App 的：

```text
apps/inventory/backend/requirements.txt
```

不要依赖开发者电脑上“碰巧已经安装”的库。应锁定经过测试的版本，并在干净环境重新安装、测试。

### npm 依赖

宿主机前端检查需要 Node.js 22 和 npm。进入 App 前端后执行：

```bash
cd apps/inventory/frontend
npm ci
npm run build
cd ../../..
```

新增前端库时，让 npm 同时更新：

```text
apps/inventory/frontend/package.json
apps/inventory/frontend/package-lock.json
```

验收使用 `npm ci`，因此只改 `package.json`、不交 lockfile 会失败。生成的 `node_modules/` 和 `dist/` 会由打包器自动跳过，不要求手工清理。

## 7. 开发者本地验证

修改后先只部署自己的 App。

Windows：

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\app-deploy.ps1 `
  -AppId inventory `
  -EnvFileName local.env.docker
```

Linux：

```bash
bash scripts/app-deploy.sh inventory local.env.docker
```

macOS 需要 PowerShell 7：

```bash
pwsh -File ./scripts/app-deploy.ps1 -AppId inventory -EnvFileName local.env.docker
```

macOS 不使用 `app-deploy.sh`，因为该脚本依赖 Linux 的 Bash、`flock` 和 `timeout`。

随后从仓库根目录至少完成以下检查。Python 路径是上一节已创建的 App 虚拟环境：

```bash
python3 scripts/appctl.py check --skip-secrets
.local/venvs/inventory/bin/python apps/inventory/backend/manage.py makemigrations --check --dry-run
.local/venvs/inventory/bin/python apps/inventory/backend/manage.py check
.local/venvs/inventory/bin/python apps/inventory/backend/manage.py test
npm --prefix apps/inventory/frontend ci
npm --prefix apps/inventory/frontend run build
```

Windows 将第一条命令改为 `py -3 scripts/appctl.py check --skip-secrets`，并使用同一节的 `$InventoryPython` 运行三个 `manage.py` 命令；两个 `npm --prefix` 命令不变。`app-deploy` 已在 Docker 内执行前端构建和 PostgreSQL migration，但它不会替开发者生成并写回缺失的 migration 源文件。

还要在浏览器实际检查登录、页面路由、写操作、错误状态和移动端布局。测试失败不能靠删测试或提交本地生成物绕过。

## 8. 生成唯一标准交付包

开发完成后，从仓库根目录运行：

```bash
python3 scripts/package_app.py inventory --base app-sdk-v1
```

这里的 `app-sdk-v1` 必须替换为任务单上的可信 tag 或完整 commit。如果负责人明确指定当前远端主线，则先运行 `git fetch origin`，再使用 `--base origin/main`。不能把自己临时创建、未经负责人确认的分支名当基准。

`--base` 没有默认值，打包命令缺少它会直接拒绝执行。这样可以避免开发者在旧任务分支上无意中把后来变化的 `origin/main` 当成任务基准。

默认产物：

```text
export/inventory.app.zip
```

ZIP 里只有 `apps/inventory/` 的源码和工具生成的 `app-package.json`，不会把其他 App、整个平台、环境文件或运行数据打进去。因此它仍然是“只交一个 App”，只是比手工压缩多了可验证的封条。

指定输出位置：

```bash
python3 scripts/package_app.py inventory \
  --base app-sdk-v1 \
  --output export/inventory-1.2.0.app.zip
```

打包器会先确认基准能解析并且是当前 `HEAD` 的祖先，再合并检查“基准到 HEAD 的已提交变化、已暂存变化、未暂存变化、未跟踪文件”。只要 `apps/inventory/` 以外有变化，默认就拒绝打包；这会直接挡住把 `packages/`、`docker/`、根配置或其他 App 的修改夹带进任务分支。Git 不可用、基准无效或历史关系不成立也会失败。

Git 子进程会清除 `GIT_DIR`、`GIT_INDEX_FILE`、`GIT_CONFIG_*` 等外部覆盖，确认仓库根目录正确，并拒绝 `assume-unchanged`、`skip-worktree` 和会被 ignore 却进入交付包的源码。已跟踪但会被打包跳过的路径同样报错。ZIP 发布前还会再次核对 Git 状态、共享指纹和全部 App 文件哈希，检查过程中发生变化不会留下可交付成品。

随后打包器会校验 App 和文件类型，并生成包含每个文件大小及 SHA-256 的 `app-package.json`。成功时会打印包路径、文件数量、原始总大小、跳过的生成物数量和部分路径、源 Git HEAD、工作区是否 dirty、解析后的基准 commit、是否放行越界变化、共享平台依赖指纹，以及整个 ZIP 的 SHA-256。打包失败不会留下半成品。

输出文件已存在时，打包器会拒绝覆盖。需要再次打包时应使用新的版本化 `--output` 路径，并把最终采用的文件和哈希明确交付，避免新旧同名 ZIP 混淆。

元数据还包含 `platformApiVersion`。当前正式包使用协议 v2，并记录标准 App 实际依赖的以下共享文件的确定性指纹：

```text
.gitattributes
.dockerignore
packages/platform-backend/platform_auth/
packages/platform-ui/
docker/backend/sitecustomize.py
docker/backend/entrypoint.sh
```

服务器验包时会重新计算当前指纹；不一致说明开发者和服务器不是同一平台基准，必须重新基于服务器公版集成、测试和打包，不能直接部署。

旧 v1 包没有可信基准和共享依赖指纹，当前导入器会拒绝；不要手工改 ZIP 内的版本号，应让开发者用当前公版重新运行 `package_app.py`。

以下缓存和生成物会自动跳过，不要求小白先手工删除：

```text
node_modules、dist
__pycache__、*.pyc、coverage、常见工具缓存和本地 venv
.runtime、日志、.DS_Store
本地上传、缓存和日志
```

以下是敏感或危险内容，不是静默跳过；发现后打包立即失败，要求开发者先确认来源并移出 App：

```text
.env、Secret、私钥和证书私钥文件
db.sqlite3、其他 SQLite 文件和数据库 dump
.git
软链接和其他特殊文件
```

无论开发者使用官方打包器还是伪造 ZIP，导入器都会再次执行自己的禁止项和逐文件校验，不能只相信包内自报的 metadata。

开发者交付时同时提供：

```text
inventory.app.zip
打包器打印的 ZIP SHA-256
基准 tag/commit
版本说明和数据库变更说明
后端测试、前端构建、人工验收结果
```

协议 v2 的 `source.gitDirty=true` 表示相对指定基准存在 App 交付变化，可能来自已提交、已暂存、未暂存或未跟踪文件，不应把它单独理解成传统的“工作区未提交”。正式合作仍应先在开发者任务分支提交 App，让 `gitHead` 可追溯。无论 App 内变化是否已提交，App 目录外的变化都会被边界检查拒绝。

`--allow-outside-changes` 只是紧急逃生口，不是普通打包参数。它会把 `source.outsideChangesAllowed=true` 写进包；服务器默认拒绝这种包。只有平台负责人已逐项审查越界变化并接受失去来源保证时，才可在只读验包或安装命令中显式加 `--allow-unverified-source`。正常合作应修正分支后重新打包，这两个参数都不得写入日常操作模板。

只收 ZIP 的流程有一个必须说清的信任边界：包内 `gitHead` 是可追溯线索，不是密码学证明，因为开发者可以自行构造 ZIP。服务器用独立的 `--expected-base` 防止任务基准被悄悄替换，再由逐文件哈希、人工代码审查和隔离测试验收实际内容。需要对抗恶意提交者时，应升级为“开发者推送任务分支，由受控 CI 从 Git commit 打包并签署 ZIP 哈希”，服务器只接受 CI 身份和签名；仅靠开发者发送文件夹无法证明完整开发历史。

## 9. 平台负责人先验包，不直接部署

把收到的 ZIP 放到 `apps/` 以外，例如服务器私有的待验目录。把开发者通过独立渠道提供的 64 位小写 SHA-256 放进变量，再运行只读验收：

```bash
git fetch origin --tags
APP_ZIP_SHA256='把开发者单独发送的64位小写SHA256填在这里'
python3 scripts/import_app.py /path/to/inventory.app.zip \
  --expected-sha256 "${APP_ZIP_SHA256}" \
  --expected-base app-sdk-v1
```

默认命令只会在临时目录安全解压和校验，结束后清理，不写入 `apps/`，不构建镜像，也不运行 App 代码。

Windows 开发者仍可完成脚手架、本地 Docker 部署、测试、打包和上面的只读验包。中央 `--install` 必须支持目录描述符相对访问和 no-follow 打开；更新已有 App 还要求 `apps/` 与 `.runtime/` 位于同一文件系统，并由 Linux 内核和该文件系统支持 `renameat2(RENAME_EXCHANGE)` 原子目录交换。导入器会在数据库备份和源码移动前完成能力探测，不支持时旧 App 原样保留，不会退回到可跟随软链接的扫描或“先移走旧目录、再移入新目录”的非原子流程。PowerShell `app-deploy.ps1` 仍可部署开发者本机已生成的 App，但它不替代中央安全导入。

把 `app-sdk-v1` 换成任务单中由平台负责人独立分配的 tag 或完整 commit。`--expected-base` 由服务器自己解析并与包内基准比较，不能只相信 ZIP 自报的字段。正常流程缺少它会拒绝验包；只有完成额外人工审查后才可用 `--allow-unverified-source` 放行。

如果不传 `--expected-sha256`，导入器仍会计算并打印 ZIP 哈希，但会明确警告“未经过独立哈希验证”。把 ZIP 和哈希放在同一封可被一起替换的消息里，只能帮助发现传输损坏，不能证明来源。

导入器会拒绝路径穿越、绝对路径、反斜杠歧义、重复路径、软链接、特殊文件、清单外文件、缺失文件、哈希或大小不符、超限包，以及 `.env`、Secret、`node_modules`、`dist`、`__pycache__`、`.runtime`、`db.sqlite3` 等禁止内容。

导入器还会拒绝协议 v1、服务器 Git 中不存在或不是服务器 `HEAD` 祖先的基准、曾用 `--allow-outside-changes` 放行且未获服务器二次批准，以及共享平台依赖指纹与服务器不一致的包。先获取负责人确认过的 Git 基准或让开发者重新基于服务器公版打包，不要一看到基准错误就加逃生参数。`--allow-unverified-source` 可在只读验包或安装时批准已经人工审查的基准/来源边界例外；它不放宽文件哈希、路径、Manifest、运行结构或共享依赖检查。

通过结构校验不等于代码可信。平台负责人仍须查看：

- `Dockerfile` 和 `nginx.conf`。
- `requirements.txt`、`package.json`、`package-lock.json` 及新增依赖。
- Django migration，尤其是删除列、批量改数据和不可逆操作。
- 后端认证、权限、文件路径、外部网络请求和命令执行。
- manifest 中的路由、服务、volume、网络和 Secret 声明。

第一次构建和测试第三方 App 应在没有生产 Secret、没有生产数据库、不能访问内网敏感服务的验收机或临时虚拟机中完成。不要把生产服务器当作代码试验机。

如果包增加额外服务或 volume，修改标准 Dockerfile、镜像/build、启动命令、用户、环境变量、健康检查、日志、网络、挂载、只读/tmpfs、ulimit、平台或 pull policy，默认验收会失败。`--allow-runtime-changes` 是覆盖 manifest schema 本来允许、但不同于标准骨架的运行文件和 Compose 设置的高风险例外，只能在平台负责人逐行审查并确认确有必要后使用；命令会打印警告。schema 禁止的宿主机访问、自定义 PostgreSQL 镜像/build 或外部存储、未批准的 `${VAR}` 插值、`cap_add` 和 `security_opt` 仍不能放行。只读验包不会生成回执；后续成功安装时，导入器才会把这次放行写入私有回执。普通 App 开发禁止为了“先跑起来”随手加这个参数。

`auth` 和 `portal` 是平台核心 App，导入器始终拒绝通过第三方 App 包安装或替换。它们只能作为平台版本升级，由平台维护者通过中央 Git、完整回归测试和专门发布流程处理。

## 10. 安装新 App

本节安装命令在中央 Linux 服务器执行。Windows 电脑用于开发、测试、打包和只读验包，不作为标准 ZIP 的最终安装端。

只安装源码、不启动容器：

```bash
python3 scripts/import_app.py /path/to/inventory.app.zip \
  --install \
  --expected-sha256 "${APP_ZIP_SHA256}" \
  --expected-base app-sdk-v1 \
  --yes
```

新 App 安装时，导入器以服务器现有全部 manifest 为准，为它重新分配两张空闲的 `198.19.0.0/16` 内 `/24` 网络，并同时改写 subnet 和 gateway。开发者本地 manifest 中的 IPAM 只是开发值，不是生产资源分配结果。

安装后检查实际改动：

```bash
git status --short --untracked-files=all -- apps/inventory
git add -N apps/inventory
git diff -- apps/inventory
python3 scripts/appctl.py check --skip-secrets
```

新 App 目录尚未进入 Git 时，单独运行 `git diff` 看不到未跟踪文件；`git add -N` 只让 Git 展示这些文件的差异内容，并没有把文件正式加入下一次提交。

确认后再生成服务器自己的 Secret 并部署：

```bash
python3 scripts/appctl.py secrets ensure --app inventory
python3 scripts/appctl.py check
bash scripts/app-deploy.sh inventory server.env.docker
```

也可以在完成代码审查、隔离测试和必要的生产备份后，让导入器完成安装及部署。首次安装没有已安装源码可供导入器自动备份；通常也没有旧业务数据，但以前删除过同名 App 或只执行过不带 `-v` 的 `docker compose down` 时，历史命名数据卷仍可能存在。部署前必须核对安装记录和 `docker volume ls`，来源不明的旧卷应先隔离或备份，不能按空数据库处理：

```bash
python3 scripts/import_app.py /path/to/inventory.app.zip \
  --install \
  --deploy \
  --env-file server.env.docker \
  --expected-sha256 "${APP_ZIP_SHA256}" \
  --expected-base app-sdk-v1 \
  --yes
```

`--deploy` 必须和 `--install` 一起使用，并要求明确提供 `--env-file`；不要在服务器上把 `local.env.docker` 误当生产配置。

安装成功后，导入器会在 `.runtime/import-receipts/` 写入权限为 `0600` 的回执，记录 ZIP 哈希、独立预期基准、服务器 Git HEAD、源边界状态、共享依赖指纹、最终安装树和改写后 manifest 的 SHA-256、是否人工放行未验证来源、实际网络、数据库备份、旧源码备份和是否部署。回执是本机运行记录，不进入 Git。只读验包即使使用了例外参数也不会生成回执。

安装和部署共用全局 `.runtime/platform-app-mutation.lock`，同一时间只允许一个 App 创建、导入或部署。看到“已有 App 导入或部署正在运行”时应等待并确认前一项结果，不要删除锁文件、设置内部跳锁环境变量或并行手工覆盖 `apps/`。

Auth 和 Portal 只会挂载 `.runtime/apps-registry.json` 这个注册表文件，不会看到含数据库快照、回执和旧源码的整个 `.runtime/`。注册表采用原子替换，已经运行的单文件 bind mount 不会因单独执行 `appctl.py prepare` 自动切换到新 inode；需要生效时使用 `app-deploy.sh`/`app-deploy.ps1`，它们会强制重建 Auth、Gateway 和 Portal。不要把 `prepare` 当作热更新命令。

## 11. 更新已有 App

已有 `apps/inventory/` 时，导入器默认拒绝覆盖。验证更新包也必须显式写出：

```bash
python3 scripts/import_app.py /path/to/inventory.app.zip \
  --replace \
  --expected-sha256 "${APP_ZIP_SHA256}" \
  --expected-base app-sdk-v1
```

上面仍然只校验、不安装。只替换源码、不部署：

```bash
python3 scripts/import_app.py /path/to/inventory.app.zip \
  --install \
  --replace \
  --expected-sha256 "${APP_ZIP_SHA256}" \
  --expected-base app-sdk-v1 \
  --yes
```

更新已有 App 时，服务器保留中央 manifest 中已有网络的 subnet 和 gateway，避免一个普通版本更新导致生产 Docker 网络漂移。导入器先把候选源码的每个文件和目录同步到磁盘，并在数据库备份前探测原子目录交换；探测失败时不会开始备份，也不会碰旧源码。

安装并部署已有 App：

```bash
python3 scripts/import_app.py /path/to/inventory.app.zip \
  --install \
  --replace \
  --deploy \
  --env-file server.env.docker \
  --expected-sha256 "${APP_ZIP_SHA256}" \
  --expected-base app-sdk-v1 \
  --yes
```

这条组合命令会在替换源码前自动备份数据库；不要在它前面重复运行同一备份命令。必须检查命令打印的备份路径并确认归档可读取。源码替换和容器部署可以恢复，已经执行的数据库 migration 不一定可以。

## 12. 生产数据库备份是更新门槛

首次安装空 App 时通常没有旧业务数据，但仍要排除同名历史数据卷。更新已有 App 时，推荐使用上一节的 `import_app --install --replace --deploy` 组合命令，让导入器在替换源码前自动创建一次备份；不要再手工创建一份相同的重复备份。

只有直接运行 `app-deploy` 更新，或先用 `import_app --install --replace` 只替换源码、稍后再部署时，才先手工运行：

```bash
python3 scripts/backup_app_db.py inventory --env-file server.env.docker
```

命令从 App manifest 找出唯一 PostgreSQL 服务，通过当前生产 Compose 模型执行 `pg_dump --format=custom`，然后用同一 PostgreSQL 服务执行 `pg_restore --list` 校验归档目录。它先写临时文件，只有 dump 成功、文件非空且归档校验通过才原子落盘，并把权限设为 `0600`；任何一步失败都不会留下最终备份。默认路径类似：

```text
backups/apps/inventory/inventory-db-20260723-091500.dump
```

这个工具只备份唯一 PostgreSQL 数据库，不包含上传文件、media、Redis、其他 volume、对象存储或外部系统，也不提供跨系统一致性快照。备份时后端仍可能继续写入；有严格恢复点要求时，必须进入维护窗口并停止全部写入者。

指定输出位置：

```bash
python3 scripts/backup_app_db.py inventory \
  --env-file server.env.docker \
  --output /secure-backups/inventory-before-1.2.0.dump
```

`import_app --install --replace --deploy` 会在替换源码前强制调用同一备份能力；备份失败时不允许继续部署。直接使用 `app-deploy` 更新、或先手工 `--replace --install` 再部署时，平台负责人必须自己先运行上面的备份命令。

导入器提供 `--skip-db-backup` 只是紧急人工恢复通道，必须和 `--install --replace --deploy` 同时出现并会打印高风险警告。正常生产协作禁止使用；数据库容器无法启动等情况应先修复备份条件，而不是跳过保护继续迁移。

工具已经自动完成“非空”和 `pg_restore --list` 格式校验；这只能证明归档可解析，不能证明业务数据一定能完整恢复。正式备份还要确认：

```text
命令明确打印了最终备份路径
自动 pg_restore --list 校验已经通过
备份时间、App ID、当前版本和操作者有记录
恢复步骤已经在非生产环境演练
```

不要把数据库 dump 放进 App ZIP 或 Git。`backups/` 已从 Git 和 Docker 构建上下文排除，但仍应把正式备份复制到受控的独立存储，并按数据敏感级别加密和设置保留期。只有验证过恢复流程的备份才算可用备份。

先在非生产环境演练恢复。默认命令只校验 custom dump 并打印计划，不修改数据库：

```bash
python3 scripts/restore_app_db.py inventory \
  backups/apps/inventory/inventory-db-20260723-091500.dump \
  --env-file server.env.docker
```

确认计划、当前代码版本和备份都正确后，生产恢复必须显式执行：

```bash
python3 scripts/restore_app_db.py inventory \
  backups/apps/inventory/inventory-db-20260723-091500.dump \
  --env-file server.env.docker \
  --restore \
  --yes
```

不写 `--yes` 时只能在交互终端输入完整 App ID 二次确认。实际恢复持有全局变更锁，先把指定 dump 复制成 `.runtime/database-restore/` 下权限为 `0600` 的私有快照，后面的校验和恢复始终读取同一份快照；即使原始 dump 在校验后被替换，也不会改变本次恢复内容。随后按以下顺序执行：验证私有快照 → 自动备份当前数据库 → 停止该 App 后端 → 使用 `--single-transaction --clean --if-exists` 恢复 → 无论成功失败都尝试重新启动后端 → 等待后端健康。`--clean` 只清理归档列出的对象，不会 drop/recreate 整个数据库，归档外的额外对象可能保留。后端重启还会按当前代码执行 migration，所以 dump 必须与当前代码兼容。

结果确定后会删除快照；关闭或删除失败只会告警，不会把成功恢复改报为失败，告警中留下的路径仍是敏感数据，检查后应手工清理。任何恢复、重启或健康检查错误都会打印恢复前安全备份路径，但工具不会自动回灌它。如果数据库恢复已经提交、随后重启或健康检查失败，命令仍会返回非零；不要把非零退出理解为数据库没有变化，也不要在不理解失败阶段、数据版本和 migration 的情况下反复重试。

## 13. “自动回滚”具体能回滚什么

`app-deploy` 部署失败时会尽力恢复：

```text
上一版 .runtime 配置
上一版 App 镜像标签
上一版 App 容器及其运行/停止状态
Auth、Gateway、Portal 的上一版集成状态
```

`import_app --install --replace --deploy` 失败时还会恢复替换前的 App 源码目录。成功替换后，旧源码会移动到当前用户所有、权限为 `0700` 的 `.runtime/import-backups/`，目录名包含时间戳和随机后缀，并记录进导入回执。它用于短期人工恢复，不是正式发布归档；应按平台回滚保留策略保存，到期后通过已审查的清理流程删除。Secret 和 Docker volume 会保留，不会因为失败被删除。

它不会自动恢复：

```text
已经执行的 Django migration
migration 修改或删除的业务数据
App 对外部系统已经发出的请求
上传文件内容的业务级变化
不可逆的第三方副作用
```

原因是后端启动时会自动运行 migration；即使容器后来健康检查失败，数据库也可能已经改变。因此生产更新必须先备份，危险 migration 应拆成“兼容扩展 → 发布代码 → 数据回填 → 后续清理”多个版本，不能在一次发布中直接删旧列并假定容器回滚等于数据库回滚。

## 14. 部署成功后必须回写中央 Git

服务器验收成功后，平台负责人把服务器实际安装的 `apps/inventory/` 提交回中央仓库：

```bash
git status --short -- apps/inventory
git add apps/inventory
git diff --cached --check
git diff --cached -- apps/inventory
git commit -m "install inventory <version>"
git push origin main
```

只有 `git diff --cached` 中确实只有已验收的 `apps/inventory/` 内容时才提交。不要在这一步使用未经检查的 `git add -A`。

这里提交的是导入后实际 manifest，包括服务器重新分配或保留的 IPAM。否则中央仓库不知道哪些 App ID、路由、服务名和网段已经占用，下一个开发者取得的就不是事实基准。

发布后为新基准打 tag，并通知所有开发者下一轮使用的新 commit。正在开发旧版本的人不能直接覆盖新版本；平台负责人应先判断是重新基于新公版开发，还是单独合并 App 内改动。

## 15. Docker 不是第三方代码安全沙箱

App Dockerfile 的构建上下文目前是整个仓库根目录，因为标准镜像需要复制：

```text
apps/<app-id>/
packages/platform-backend/
packages/platform-ui/
docker/backend/
docker/frontend/
```

根 `.dockerignore` 会排除环境文件、Secret、`.runtime`、备份、测试报告和常见本地数据，减少它们被 Dockerfile `COPY` 进去的风险。构建上下文本身仍包含其他 App 的非敏感源码和平台公共包，但默认导入只接受脚手架标准 Dockerfile；标准 Dockerfile 只复制当前 App 和明确的公共包。如果平台负责人用 `--allow-runtime-changes` 放行自定义 Dockerfile，它就可能读取构建上下文里的其他非忽略源码，因此必须在隔离机器审查和构建。

以下内容都可能执行第三方代码：

```text
Dockerfile 的 RUN
pip 安装包的构建脚本
npm install/ci 的 lifecycle scripts
Django migration
应用启动命令
测试命令
```

manifest 校验会禁止宿主机端口、host 网络、设备、`privileged` 和宿主机 bind mount 等明显越界配置；包导入还会直接拒绝 `cap_add` 和 `security_opt`。平台负责人仍要检查 `user`、`entrypoint`、`command`、外部镜像、健康检查和所有网络连接声明。

因此正确顺序是：校验包结构和哈希 → 人工审查 → 隔离环境构建和测试 → 生产备份 → 生产安装/部署。不能因为“只开放 8080”或“代码在容器里”就跳过审查。

## 16. 一轮合作何时才算结束

下面全部完成，才是一轮闭环：

```text
[ ] 开发者使用了指定公版 commit/tag
[ ] 平台负责人预留了唯一 App ID
[ ] 开发者只修改 apps/<app-id>/
[ ] package_app.py 使用了任务指定的 --base，且未放行越界变化
[ ] migration 和依赖锁文件完整
[ ] 后端测试、前端构建和页面验收通过
[ ] package_app.py 生成 v2 标准 ZIP、共享依赖指纹和 SHA-256
[ ] import_app.py 默认只读校验通过
[ ] 第三方代码和 migration 已审查
[ ] 隔离环境构建、启动和健康检查通过
[ ] 更新已有 App 前已备份并验证数据库
[ ] 生产使用 server.env.docker 部署成功
[ ] Portal、登录、权限、API 和健康状态已复验
[ ] 服务器实际 App 目录已提交回中央 Git
[ ] 新基准 commit/tag 已通知下一轮开发者
```

缺少最后的 Git 回写，就只是“这台服务器暂时跑起来了”，还不是可持续的多人协作。
