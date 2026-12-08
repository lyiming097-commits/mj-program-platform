# 期望完成时间必填发布记录

2026-11-16 10:29（北京时间），用户确认“部署”后，发布首页公共「我要提议」弹窗及提议应用桌面新建/编辑表单的日期必填规则。显示红色星号，留空或清空后保存显示“请选择期望完成时间”，填写后允许保存。手机端保留选填。

本次只切换 `feedback-frontend` 与 `portal-frontend`，未修改后端、数据库或运行时平台配置。其他独立应用已编译的公共组件随各自后续发布更新。

## 构建与验证

- 提议应用从当前线上镜像对应的 Docker 构建缓存恢复源码；门户采用上一轮已发布源码快照。修改前分别核对 3 个、191 个构建文件，与线上内容逐字节一致。
- 只向两份基线叠加 `FeedbackFormPage.vue` / `PlatformFeedbackDrawer.vue` 的必填修改，未合入工作区其他待发布变化。
- 正式构建和正式网址各通过 6 项浏览器检查：1440/1024 宽度下的首页入口和应用内新建、历史空日期记录编辑、390 宽度下手机选填。验证留空与清空拦截、补填后日期随请求提交。所有业务 API 使用隔离模拟，未创建真实提议。
- 两个前端健康，Nginx 配置检查通过；公网 192 个静态资源与发布构建一致，旧哈希资源保留。匿名提议 API 仍返回 401。环境、挂载、网络及其他容器核对保持原状。

## 备份与回滚

版本：`expected-date-required-20261116-102037`。

备份目录：`backups/apps/feedback/expected-date-required-20261116-102037/`，实际位于 `/dev/sda` XFS 新盘，UUID `b6a8a116-d267-4755-b300-758729d7750b`。包含前端镜像、线上静态文件、源码、私有运行配置、校验和及发布证据。

结果：`result.json`；公网交互：`public-browser.json`；截图：`evidence/public-portal-1440.png` 等。`baseline-verification.json` 记录发布基线核对，`backup-integrity.json` 记录备份完整性。

回滚命令会先检查目标服务尚未被后续版本替换：

```bash
python3 backups/apps/feedback/expected-date-required-20261116-102037/release.py --rollback
```

仅恢复这两个前端服务和镜像标签，不回退业务数据。
