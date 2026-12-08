# 人事行政系统

App ID 为 `hr-administration`。组织架构、人员和部门关系由人事系统自己的数据库保存，平台身份和后台管理访问资格沿用 Auth 会话。

- 正式入口为 `/hr-administration/`，电脑端工作台入口在「产研管理」。统一预览入口为 `/__preview/start?app=hr-administration`。当前组织页可浏览部门、主管和在职成员，支持名称、ID、全拼和拼音首字母搜索。
- 正式前端和统一预览都通过 `GET /api/hr-administration/organization/directory` 读取人事系统的 PostgreSQL 数据。后端通过平台 Auth introspection 校验会话和后台管理权限。
- 初次导入复制现有钉钉部门、组织启用标记、在职及离职人员、部门归属和主管关系。源账号、权限规则和会话数据不在复制范围内。导入命令只初始化空库，重复导入同一快照保留人事库的已有修改。
- `tools/export_auth_directory.py` 仅供一次性迁移，在 Auth 服务自身进程环境中以只读事务导出，运行时应用不读取 Auth 组织接口或数据库。
- 首次正式发布使用预览人事库中的现有组织快照初始化 PostgreSQL。

## 验证

```bash
python3 apps/hr-administration/backend/manage.py test hr_administration_api
python3 apps/hr-administration/backend/manage.py makemigrations --check --dry-run
python3 scripts/appctl.py check --skip-secrets
npm --prefix apps/hr-administration/frontend run build
```
