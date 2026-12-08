# 陈子耀个人任务自审例外正式发布

用户明确授权后，于 **2026-11-19 14:24:47（上海时间）** 同步发布迈杰服务前后端，陈子耀（`0557471237729016`）的个人任务自审例外已在生产生效。

正式入口：<https://oa.hzmaijie.com:4433/after-sales-2/presales-platform/>。

## 生效范围与操作

- 售前任务的负责人、审核人可以同时选择陈子耀。按精确字符串 userId 判断，保留前导零；其他身份仍互斥。
- 有权管理项目任务的人员可在创建／编辑任务时进行双选。刷新已打开页面后使用新前端。
- 任务仍需先开始、提交审核，再由有效身份为陈子耀的指定审核人通过或打回，不自动通过。
- 应用使用权、CRM 项目范围、已结束项目只读、指定审核人、版本冲突及代理身份规则继续生效。操作者的个人例外不会传递给其他代理目标。
- 实际自审任务的提交快照和业务事件记录 `selfReviewExceptionUserId`。未自动改派已有任务，也未回填历史记录。

## 发布范围与验证

仅发布个人例外所需的四个运行文件：两个前端、两个后端。前端使用最近正式源码及共享包为基线，后端以实际正式镜像为基线；镜像文件比较确认只有策略文件和任务接口改变。未包含项目等级分项或其他应用的在途修改。

- 显式 `server.env.docker` 配置预检、统一隔离构建通过；本次前端构建与已确认候选的全部36个静态文件逐字节一致。
- 已确认候选后端镜像测试共51项，48通过，3个既有PostgreSQL并发项在SQLite下跳过；本次发布使用同一已验证镜像。未将跳过项计作通过。
- 已确认候选真实dist的个人例外浏览器专项5项通过，当前任务看板综合回归1项通过。浏览器使用模拟接口，未通过生产任务、真实审核或催办做测试写入。更早旧任务卡片夹具超时的边界见[开发验证记录](task-self-review-preview-2026-11-19.md)。
- 独立无网络Nginx检查234个新旧静态文件，全部哈希及读取权限通过，保留旧哈希资源供已打开页面使用。
- 正式公网17项入口、健康及匿名权限边界检查通过；233个公网文件SHA-256与候选一致。未登录的任务选项、看板及业务接口仍返回401。
- 生产策略模块检查确认名单仅含`0557471237729016`，错误前导零和其他ID不会命中。前后端、数据库及渲染服务均健康，其他99个运行容器的ID、镜像及启动时间未变，平台运行配置未改写。

切换及上线检查耗时 **43.43秒**。未新增数据库迁移；启动沿用原有迁移检查，明确返回“No migrations to apply”。未恢复或重写业务数据库。

前端镜像：`sha256:1f212aa5e92811e262c986db001bc6cf9b658c1b0a43425dbfe2b69e2f5f5054`。后端镜像：`sha256:951c6d441b8c3cc128f8bbbd48c85095495c3188969f17e2c25a11bb48683597`。

本轮没有代操作真实用户钉钉会话或提交生产任务；双选保存、指定审核及拒绝其他身份的交互证据来自已确认的隔离测试，线上核验为实际代码、静态资源、健康和匿名边界。

## 备份与回退

发布批次：`backups/apps/after-sales-2/release-self-review-20261119-061819/`。写入前确认底层为`/dev/sda`对应XFS，UUID `b6a8a116-d267-4755-b300-758729d7750b`。

包含在线数据库dump、11个附件文件、旧前后端镜像、生产旧后端源码、旧静态文件、候选源码、私有运行配置、归档可读性检查及SHA-256。在线备份期间业务继续运行，不作为停写后的原子冻结快照；本次无数据合并或结构变化。

回退使用本批次`rollback.compose.private.json`，仅恢复`after-sales-2-backend`与`after-sales-2-frontend`，随后将对应正式镜像标签恢复为`release-state.json`的原镜像。已成功发布的批次有`opened`标记，禁止重跑`publish.py`。不因代码回退直接回灌数据库或删除上线后的业务；已生成的个人自审任务需保留并评估处理。

切换前第一次探测因调用者默认Python缺少HTTPS支持而停止，尚未改动生产；改用`/usr/bin/python3`后完成发布，无生产回退。后续执行本批次脚本使用系统Python。

证据：[发布结果](verification/release-task-self-review-2026-11-19/deployment.json)、[公网资源与权限](verification/release-task-self-review-2026-11-19/production-http.json)、[生产策略](verification/release-task-self-review-2026-11-19/production-policy-check.json)、[上线健康](verification/release-task-self-review-2026-11-19/post-release-check.json)、[备份检查](verification/release-task-self-review-2026-11-19/backup-validation.json)、[候选浏览器](verification/release-task-self-review-2026-11-19/preview-dist-browser.log)、[候选后端测试](verification/release-task-self-review-2026-11-19/preview-backend-image-tests.log)。
