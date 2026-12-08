# 审批性能优化正式发布（2026-11-12）

用户明确要求“发布”后，审批后端查询优化和首页“发起审批 → 更多”加载优化已正式上线。正式入口：<https://oa.hzmaijie.com:4433/__preview/exit>。已打开页面需刷新；钉钉内可关闭平台页后重新进入。

## 发布范围

- 组织目录保留实时版本检查，同版本完整人员快照在进程内最多复用 60 秒；申请详情按主键读取，个人列表和待办先筛选数据库候选再执行原权限判断。
- 新增查询索引与超过 500 ms 的慢请求日志。日志不记录申请内容、人员身份、凭据或 SQL 参数。
- 首页“更多”先显示流程目录，合并同身份的并发重复读取；成员草稿仍等待必要目录，重试读取最新流程。

后端直接发布通过 128 项测试的候选镜像。前端以正式设置页版本 `approval-settings-20261112-052637/source` 为基线，零模糊匹配应用已审核补丁，仅修改 `api.ts`、`EmployeePortal.vue`、`ApprovalWorkspace.vue`、`Designer.vue` 四个文件。人员排查的新布局继续留在预览。门户及其他应用容器未变更。

## 版本与备份

发布目录：`.runtime/approval-performance-20261112-064535/`。

| 服务 | 正式镜像 SHA256 |
| --- | --- |
| 审批后端 | `fee83aeb3f3098457860ad6f326dd5bcf52a0b0b997bb3963ec173c7b7821a96` |
| 审批前端 | `88fc09caa65676d8c8822447028b2e6d4b143ed0d259106177c83e3f016ea39b` |

两个镜像均保留 `approval-performance-20261112-064535` 版本标签，并更新对应 `server` 标签。前端入口为 `/form-designer/assets/index-DflBa1Y0.js`；旧哈希资源保留，已打开页仍可加载原资源。

持有平台变更锁后备份审批 PostgreSQL，`previous/approval-before.dump` 为 110,014 字节，SHA256 为 `574bb1410bcc9f6453daec0f69b0740a07817ebe89919dd4322c6c988a119ca0`，通过 `pg_restore --list` 验证。数据库中的图片和附件随该备份保存。私有运行配置和回退配置仅保存在服务器发布目录。

现网关闭了启动时自动迁移，因此备份后通过同一候选镜像的一次性容器显式执行本 App 迁移。`0006_workflow_query_indexes` 成功应用；`workflow_run_people_gin`、`workflow_run_applicant_idx` 均有效，GIN 设置为 `fastupdate=off`。本次不重写业务记录。

## 验证

- 候选后端 128 项测试通过，Django 检查和迁移检查通过；隔离 PostgreSQL 的 0006 → 0005 → 0006 往返保持 3,000 条模拟记录数量及内容摘要不变。
- 冻结前端正式构建及 TypeScript 检查通过；`appctl check` 验证 21 个 manifest 和本机 Secret 文件。
- 发布前冻结构建的 21 项针对性浏览器检查通过，覆盖慢目录下的申请详情、“更多”加载与重试、成员草稿、普通成员发起和处理、设置权限及手机入口。
- 发布后核对前后端镜像与健康、首页和 4 个新哈希资源逐字节匹配、旧哈希资源可用。受保护目录、权限及申请接口匿名访问返回 401；退役旧审批页面和 API 仍返回 410。
- 发布后从正式网址加载真实静态资源，再次通过上述 21 项浏览器检查（7 项首页、14 项集成，0 失败）。启动日志未发现异常堆栈、致命错误或工作进程超时。证据见 `completion.json`、`public-home-browser.log`、`public-integration-browser.log` 和 `post-release-log-summary.json`。

浏览器业务接口均使用隔离模拟数据，没有向生产写入示例申请或修改权限；本轮未重新登录真实账号，未验证钉钉原生客户端耗时。性能对比是只读组织接口和隔离数据库业务函数测量，详见 [慢接口优化记录](slow-api-optimization-20261112.md)，不作为线上完整接口延迟承诺。

## 回退

```bash
python3 .runtime/approval-performance-20261112-064535/release.py --rollback
```

脚本取得平台变更锁，拒绝覆盖后续版本，只恢复本次之前的审批前后端镜像及 `server` 标签。新增索引与原后端兼容，普通回退保留索引和当前业务数据，不自动恢复数据库，避免覆盖上线后的新申请。

发布结果见 `result.json` 的 `backendPublished=true`、`frontendPublished=true`，以及 `apply.log` 的 `APPROVAL_PERFORMANCE_PUBLISHED`。源文件清单、哈希、补丁、迁移输出与上线前后容器快照均保存于发布目录。
