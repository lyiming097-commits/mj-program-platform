# 迈杰开发平台

企业业务平台源码，采用 Vue 3、Django、PostgreSQL、Redis、Celery 和 Docker。仓库包含 26 个应用的源码，以及共享前后端组件、平台运行框架和部署脚本。

应用涵盖统一身份中心、门户、CRM、财务报销、表单审批、售前售后服务、商城、产品档案、采购、生产排程、仓储、任务管理等。各应用的功能及环境要求见对应目录中的 README 和 `app.manifest.yaml`。

## 目录

| 目录 | 内容 |
| --- | --- |
| `apps/` | 平台应用的前后端源码、数据库迁移和应用清单 |
| `packages/platform-ui/` | 共享 Vue 界面组件、会话和请求工具 |
| `packages/platform-backend/` | 共享后端鉴权和服务调用代码 |
| `platform_runtime/` | 应用注册、脚手架、打包、导入和发布工具 |
| `scripts/` | 平台启停、部署、备份和验证脚本 |
| `docker/`、`compose.yaml` | 公共镜像入口、网关和基础服务配置 |
| `docs/`、`skills/` | 开发规范、接口说明和运维文档 |

## 本地启动

先安装 Git、Python 3 和 Docker Desktop，并确认 `docker compose version` 可用。

```powershell
git clone https://github.com/lyiming097-commits/mj-program-platform.git
cd mj-program-platform
Copy-Item local.env.docker.example local.env.docker
powershell -ExecutionPolicy Bypass -File .\scripts\docker-up.ps1 local.env.docker
```

默认入口为 `http://localhost:8080`。首次启动会生成本机独立 Secret，并构建镜像、初始化数据库。具体配置、登录方式和故障排查见[本地 Docker 启动指南](docs/LOCAL_DOCKER_START.md)。

## 源码与运行数据

本次从 `mj_program_platform.zip` 导入源码。密钥文件、本地环境配置、数据库、导出包、构建产物和验证截图已排除。环境模板保留在 `*.env.docker.example` 和 `.env.docker.example` 中，实际业务配置由运行环境提供。

平台清单静态检查命令为 `python scripts/appctl.py check --skip-secrets`。该命令检查应用配置，不检查运行环境中的 Secret。

CI 配置保存在 `.github/workflow-reference/auth-portal-checks.yml`。当前上传凭据缺少 GitHub `workflow` 权限，配置暂以参考文件保存。
