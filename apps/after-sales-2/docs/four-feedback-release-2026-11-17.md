# 项目管理四项优化正式发布（2026-11-17）

用户明确要求“正式发布”后，于 **2026-11-17 16:39:29（Asia/Shanghai）** 完成前后端上线。正式入口：<https://oa.hzmaijie.com:4433/after-sales-2/presales-platform/>，门户进入“销售管理 → 迈杰服务 → 售前服务 → 项目管理”。

## 发布内容

- 金额表头和数据统一左对齐；“项目性质”改为“项目类型”，包括项目CSV表头，内部参数和数据语义保持兼容。
- 移除桌面项目销售内容下拉，保留列表／详情的真实组合，旧URL条件继续可见、可清除。
- 项目信息内的唯一基本信息面板默认只读，“编辑资料”原位开放字段，支持保存／取消；版本冲突、失败及离开保护保留。
- 隐藏正常CRM后台同步提示，自动刷新、查询加载及真实错误提示保留。原手机入口和权限保持原有实现。

开发与模拟浏览器验证、隔离后端48项测试及截图见[四项优化记录](four-feedback-2026-11-17.md)。

## 发布与回退

仅替换本应用前后端两个容器，数据库及附件卷保留，渲染服务未更换。平台共享发布锁此前被其他任务占用，本应用等待其释放后执行。首次尝试的校验解释器缺少HTTPS模块，触发镜像自动回退；确认正式入口正常后改用系统`/usr/bin/python3`重试成功，未回灌业务数据库。首次尝试的日志和状态已单独归档。成功批次的切换与线上核验耗时 **50.34秒**。核对其余97个既有`mj_`容器，ID、镜像、启动时间及健康状态均未变化。平台运行配置哈希未变。

| 服务 | 镜像标签 | 镜像ID |
| --- | --- | --- |
| 后端 | `mj_program/after-sales-2-backend:release-20261117-082659` | `sha256:5df3da3d4f9e3083a722ecff97350ed242daf5f5d2e7953c038f8f5aead984b6` |
| 前端 | `mj_program/after-sales-2-frontend:release-20261117-082659` | `sha256:bf10ea1d0b51ae10cb54298ed0b1b381a259ec8fc221f25efffca6798544583b` |

两项`:server`标签和当前发布指针已更新。使用冻结源码及生产参数构建；后端沿用已校验的依赖和认证环境，前端保留旧哈希资源供已打开页面访问。

备份目录：`backups/apps/after-sales-2/release-20261117-082659/`，位于指定新盘`/data/disk1/backups/mj_program_platform/`。写入前确认`/dev/sda`、XFS及UUID `b6a8a116-d267-4755-b300-758729d7750b`。数据库、附件、旧镜像、前后端代码／资源、冻结源码及私有运行配置均已备份并记录SHA-256。

数据库备份实际恢复到无外网、无宿主端口的独立PostgreSQL；候选后端Django check、migrate --check、makemigrations --check --dry-run及CSV新表头只读验证通过，附件归档逐文件哈希核对一致，测试容器已移除。没有模型变更或待执行迁移。

私有候选／回退Compose、publish.py、deployment.log及opened标记保存在备份目录。回退只恢复本应用镜像和容器，不回灌开放后的业务数据库；不要重跑已有opened标记的批次。

## 线上核验

- 11项HTTP检查通过：正式新旧入口及存活／就绪正常；匿名会话、项目查询、产值、月报和任务保持401。门户健康接口为200。
- 130个新旧公开资源逐个通过HTTP SHA-256核对；120个后端Python文件与冻结源码一致。
- 正式后端只读验证CSV使用“项目类型”，不再使用旧表头，并回归交付时间、资料能力、人员版本、自审拦截及旧销售内容条件兼容。
- 发布前后45张表记录数一致，1694条项目、7条任务、7.00小时有效工时、11个附件一致；附件路径、大小和SHA-256未变。
- 生产Django check及migrate --check通过。未写生产测试数据、伪造业务身份、发送催办或执行核算确认。没有真实钉钉会话，登录后的交互及业务保存沿用已通过的模拟浏览器和隔离后端验证。

证据：[发布结果](verification/release-four-feedback-2026-11-17/deployment.json)、[HTTP与资源](verification/release-four-feedback-2026-11-17/production-http.json)、[线上能力及源码](verification/release-four-feedback-2026-11-17/production-capabilities.json)、[数据核对](verification/release-four-feedback-2026-11-17/inventory-summary.json)、[恢复检查](verification/release-four-feedback-2026-11-17/restore-check.json)、[容器及门户复核](verification/release-four-feedback-2026-11-17/post-release-check.json)。
