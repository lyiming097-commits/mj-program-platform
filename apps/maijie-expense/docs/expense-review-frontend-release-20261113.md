# 报销已阅及费用明细正式发布

用户授权“好的将这些修改发布”，于 2026-11-13 11:39（北京时间）完成正式前端及工作台入口更新。已发布的配套后端继续提供已阅、费用归属、出行日期与税额计算能力。

## 本次上线

- 逐笔已阅：当前审批人核对费用后可保存或取消，显示核对人和时间；与标记问题互斥，按节点及提交轮次隔离。
- “已阅”和“操作”并排固定在右侧，优化列宽、窄抽屉及横向滚动，支持键盘浏览。
- 费用归属：部门费用、售后费用、项目费用；项目从当前账号有权访问的 CRM 项目中搜索、选择并保存。
- 费用类型彩色图标，覆盖现有类型、别名及自定义类型的默认图标。
- 费用发生日期使用实际出行日期，与开票日期独立；铁路电子客票符合规则时自动补算税额及不含税金额。
- 详情概览自动汇总整单可抵扣税额，显示待确认笔数；筛选、排序、分页不改变合计。

正式入口：`/maijie-expense/release-20261113-expense-review/`。工作台已采用此地址。先保存正在编辑的内容，再关闭并从工作台重新打开“财务报销”；不强制刷新未保存窗口。

[统一前端预览](https://oa.hzmaijie.com:4433/__preview/start?app=maijie-expense)继续保留，发布后健康检查正常。

## 验证

- 沿用上一正式版本源码与共享组件基线，叠加 22 个应用业务／测试文件，以及费用归属远程项目选择所需的 `PlatformSearchSelect.vue` 依赖更新。其他共享组件未随工作区改动带入。
- 正式候选源码 149 项前端单元测试全部通过，Vite 生产构建通过；保留既有大包提示。
- 对最终生产构建执行已阅、费用归属、分类筛选／日期排序／固定区域／税额概览、铁路税额、独立日期、必填与草稿、退回提醒、类型图标八组浏览器回归。已阅覆盖 2560／1920／1536／1440／1024／390，其余主要交互覆盖 1440／1024／390，另测旧后端能力、权限失败与重试。浏览器登录及业务接口全部模拟，无生产业务写入。
- 真实 HTTP 缓存回归通过：保留旧入口 HTML 缓存，重新进入工作台可加载新入口和新资源；同时验证出行日期、开票日期独立及铁路税额计算。未进行原生钉钉人工验收。
- 正式容器文件、191 个公开静态资源哈希、新旧／规范入口 HTML 和缓存头均匹配候选构建；旧资源保留，实际 Portal 模块路径已更新。
- 已发布后端保持健康，税额能力 2、费用归属能力 1、迁移状态及匿名业务接口拒绝访问检查通过。逐笔已阅后端及 PostgreSQL 240 项验证见 [配套后端发布记录](item-reviews-backend-release-20261113.md)。
- 平台 manifest 检查通过（该检查跳过 Secret）；发布准备另校验目标应用 Secret 文件权限。Auth 绑定注册表及无关容器保持原状，网关、工作台、报销与统一预览健康。

## 备份与回退

发布源码、镜像、数据库、附件、原配置及回滚脚本：

`backups/apps/maijie-expense/expense-review-frontend-20261113-release/`

写入前核验实际存储为 `/dev/sda` 的 XFS，UUID `b6a8a116-d267-4755-b300-758729d7750b`，挂载到 `/data/disk1/backups/mj_program_platform`。

- `previous/images.tar`：旧前端镜像完整备份，归档校验通过。
- `previous/media.tar.gz`：附件备份，目录校验通过。
- `previous/expense-before.dump`、`previous/expense-prepublish.dump`：数据库备份，`pg_restore --list` 校验通过。
- `source-manifest.json`、`approved-source-changes.json`、`backup-artifacts.json`、`prepared.json`、`result.json`：源码范围、文件哈希、备份、部署与验证证据。
- `*-browser.log`、`browser-artifacts/`、`cache.log`、`cache-regression/`：浏览器日志和截图；已人工核对桌面已阅布局及项目选择截图。

前端镜像：`sha256:f73ac84f819c0e0647e426cdf2a48bb0738539a90447f986a3873e358ee35ab1`。

确认没有后续发布后，可执行：

```bash
python3 backups/apps/maijie-expense/expense-review-frontend-20261113-release/release.py --rollback
```

回退仅恢复旧前端和工作台入口，保留后端、数据库结构及发布后的业务数据。脚本持有平台发布锁，检查后续版本漂移；不自动回灌数据库。
