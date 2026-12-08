# 我要奖励

独立的内部奖励审批与执行 App，采用 Vue 3 前端、Django API 和 PostgreSQL 数据库。

## 工作流

`申请奖励 -> 奖励审批 -> 奖励执行 -> 奖励确认 -> 完成归档`

审批支持多人会签、加签、退回补料和否决；执行支持补充审批与直接转交，奖励对象确认未落实时退回执行。

## 本地检查

```bash
cd apps/reward/backend
python3 manage.py check
python3 manage.py test reward_api

cd ../frontend
npm ci
npm run build
```

<!-- software-suggestions-rollout -->
## 本软件优化建议（桌面）

桌面工作台新增「本软件优化建议」，地址为 `/reward/suggestions/`；共用应用模板的 `PlatformSoftwareSuggestions`。建议按 App ID 隔离，经 `/api/feedback/apps/reward/suggestions` 正式接口读写，保留本应用原有访问与业务权限；建议服务仍独立校验我要提议的使用权限。原型版本管理沿用原建议和附件记录。

支持状态表格、关注/未读提醒、富文本与图片、视频附件、讨论意见弹窗、编辑、软删除、转为任务及真实任务抽屉；建议不提供分类或阶段字段。宿主导航、浏览器返回和门户提醒深链接入草稿/提交保护。手机菜单保持原有入口；桌面专用系统仍按原终端范围使用。
