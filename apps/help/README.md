# 我要帮助

`help` 是独立的内部求助与协作 App。门户入口为 `/help/`，业务 API 前缀为
`/api/help/`。它拥有独立的 PostgreSQL 数据库、上传卷、网络与 Secret，不读取或
共享其他 App 的业务数据。

## 功能范围

- 求助创建、编辑、筛选、分页、标题联想和富文本图片粘贴。
- 帮助负责人、最多 50 名协助人和期望解决时间。
- 求助池、帮助中、解决待确认、取消待确认、已解决和已取消流程。
- 帮助进展、负责人转交、修改历史、软删除、恢复和管理员彻底删除。
- 单个不超过 20MB 的 MP4、MOV 或 WebM 视频附件。
- 基于 Auth 组织架构的管理员与普通用户权限；系统管理员具有隐式管理权限。

首次部署不会创建默认分类。应用详情沿用平台 `PlatformDetailDrawer`，桌面端和移动
端使用相同的列表、抽屉和未保存退出行为。

## 目录

- `backend/help_api/`：模型、API、组织权限和测试。
- `frontend/src/components/help/`：求助列表、表单、详情、过程和分类组件。
- `app.manifest.yaml`：服务、路由、网络、数据库、上传卷和 Secret 声明。

## 验证

在仓库根目录执行：

```bash
/usr/local/python_env/anaconda3/envs/mj_program/bin/python apps/help/backend/manage.py makemigrations --check --dry-run
/usr/local/python_env/anaconda3/envs/mj_program/bin/python apps/help/backend/manage.py check
/usr/local/python_env/anaconda3/envs/mj_program/bin/python apps/help/backend/manage.py test
npm --prefix apps/help/frontend ci
npm --prefix apps/help/frontend run build
python3 scripts/appctl.py check
```

本地验证不需要启动或变更 Docker 服务。部署时由平台根据 manifest 创建独立资源并
运行 `0001_initial` 迁移。

<!-- software-suggestions-rollout -->
## 本软件优化建议（桌面）

桌面工作台新增「本软件优化建议」，地址为 `/help/suggestions/`；共用应用模板的 `PlatformSoftwareSuggestions`。建议按 App ID 隔离，经 `/api/feedback/apps/help/suggestions` 正式接口读写，保留本应用原有访问与业务权限；建议服务仍独立校验我要提议的使用权限。原型版本管理沿用原建议和附件记录。

支持状态表格、关注/未读提醒、富文本与图片、视频附件、讨论意见弹窗、编辑、软删除、转为任务及真实任务抽屉；建议不提供分类或阶段字段。宿主导航、浏览器返回和门户提醒深链接入草稿/提交保护。手机菜单保持原有入口；桌面专用系统仍按原终端范围使用。
