# 售前字段与界面统一正式发布

用户授权“发布”后，于 **2026-11-18 15:35:29（上海时间）** 正式更新迈杰服务前后端。

正式地址：<https://oa.hzmaijie.com:4433/after-sales-2/presales-platform/>，从“销售管理 → 迈杰服务 → 售前服务”进入。

## 发布内容

- 以《售前项目管理平台-1.html》统一桌面字体、标题、表格、标签、按钮和弹出菜单主题，保持区块顺序和十九节点布局。
- 移除列表、详情摘要和新版桌面CSV的“项目销售内容”；保留“项目类型”、原CRM数据及可清除的历史筛选条件。
- “项目预计交付时间”改名“启动时间止”，仍按CRM原年月显示。空分组使用对应字段名。
- 下拉选中条件在失焦、刷新和返回后保持高亮；项目详情三页签采用独立圆角按钮。
- 任务统一三档紧急程度：原critical为非常紧急、urgent为紧急、normal及low为一般；项目紧急程度独立。列表、看板、详情、筛选、排序和新版CSV使用同一口径。
- 新增urgencyLevel接口能力和桌面CSV契约；旧接口、旧导出及历史低优先级保持兼容。普通保存不改写旧优先级，明确修改时校验并记录审计；审核快照不批量改写。
- 此前数据总览／产值统计子页签、七岗面积绩效、任务看板和金额确认保留。手机原入口、顶部栏和侧栏沿用原界面。

## 验证

- 显式指定server.env.docker完成生产配置预检及隔离源码统一构建。共享包固定为前次生产版本；后端只覆盖已验收的4个文件（含2个测试文件），其余生产源码及依赖保留。
- 在无外部网络的临时PostgreSQL恢复本次备份，候选后端79项专项测试通过；check、migrate --check及makemigrations --check --dry-run通过。本轮无数据库结构变更、迁移、回填或生产测试写入。
- 候选Nginx验证196个新旧静态文件的SHA-256及读取权限，保留旧哈希资源，兼容已打开页面；实际构建页面浏览器检查通过。开发预览阶段另有38项交互及兼容检查，详见[预览验证](ui-unification-preview-2026-11-18.md)。
- 正式公网17项入口、健康和匿名访问边界检查通过，195个实际静态资源与候选哈希一致。运行后端的123个Python文件与冻结源码一致；只读事务验证紧急程度映射、任务序列化、新旧项目CSV、能力声明和原项目资料能力。
- 前后端均健康；其他97个正式容器ID、镜像、启动时间及平台运行配置保持不变。
- 上线后清点项目1698条、任务8条（均含软删除），有效工时7.00小时，附件11个；附件哈希保持一致，切换前后表记录数无变化。本次不发送真实催办，不代操作真实钉钉设备登录。

切换及上线验证耗时 **51.22秒**。镜像：

- 前端：`sha256:dd0e1b0b14b245ab30b56d8838068a9137974a7669d7ca5539335920ea7f640a`
- 后端：`sha256:5fc87a4ff8e7feb2c33ba7facb081de1d191bcc24339b81decd2e84323c5a167`

## 备份与回退

备份位于 `backups/apps/after-sales-2/release-ui-unification-20261118-072929/`，包含旧前后端镜像、数据库dump、附件、静态资源、生产后端源码、候选冻结源码和私有运行配置。写入前确认底层为/dev/sda的XFS，UUID为b6a8a116-d267-4755-b300-758729d7750b，未写入系统盘备份目录。

回退时使用该批次rollback.compose.private.json，仅恢复两个应用容器和旧镜像标签，不恢复在线业务数据库。本轮无模型迁移，新旧API兼容。成功批次带opened标记，禁止重复运行publish.py。脚本在候选失败时自动恢复尝试切换的容器；本轮正式切换成功，未触发回退。

证据：[发布结果](verification/release-ui-unification-2026-11-18/deployment.json)、[公网核验](verification/release-ui-unification-2026-11-18/production-http.json)、[后端只读核验](verification/release-ui-unification-2026-11-18/production-capabilities.json)、[恢复与测试](verification/release-ui-unification-2026-11-18/restore-check.json)、[上线健康](verification/release-ui-unification-2026-11-18/post-release-check.json)。截图来自候选构建及模拟业务接口：[项目列表](verification/release-ui-unification-2026-11-18/screenshots/projects.png)、[项目信息](verification/release-ui-unification-2026-11-18/screenshots/info.png)、[流程](verification/release-ui-unification-2026-11-18/screenshots/flow.png)。
