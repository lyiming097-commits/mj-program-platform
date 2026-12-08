# 拆单单件编辑（2026-12-01，已正式部署）

拆单表保留左侧“合计数量”、右侧“单件”的列位置，将子产品数量输入框移至“单件”。修改单件时按对应合同产品数量相乘，合计数量仅显示计算结果，精度沿用三位小数。例如合同产品数量 66，单件 2，合计数量为 132；单件 0.125，合计为 8.25。

保存仍使用现有阶段“保存”按钮，向原接口一起提交 `perUnitQuantity`（单件）和 `quantity`（合计）。清空输入保留空草稿，保存失败不丢输入，已完成或无权限时只读。未修改的历史记录不批量改写；没有单件字段的历史行从合计和来源数量推算，已移除来源的行使用来源快照，完全没有来源的独立行按基数 1 计算。

此次仅修改商务管理系统前端，已于 2026-12-01 15:19:33（北京时间）正式部署，统一预览同时保留。原后端已经支持这两个字段及数量校验，无需新增接口或数据迁移。

验证覆盖 66 × 2、小数、清空再填、保存与刷新、409 保留草稿、完成后的只读，以及 1440 × 900 和 1024 × 768 桌面布局。阶段浏览器回归 12 组、工作区保存、前端构建和 24 个应用清单检查通过（清单检查跳过 Secret）。浏览器使用隔离 Mock API 及网络守卫，无真实业务写入；直连预览产生的 HMR 握手提示单独记录。

后端沿用原接口，SQLite 内存数据库回归共 559 项，557 项通过、2 项按既有条件跳过；Django 系统检查无问题。本次没有数据库结构或生产环境变更。

证据目录：`.codex-artifacts/order-split-per-unit-20261201-jm55Ei/`。数量列截图为 `preview/inline-split-products-inline-products-1440.png`，浏览器断言和网络守卫分别见 `preview-browser.log`、`preview-network-guard.json`、`workspace-browser.log`、`workspace-network-guard.json`。

## 正式发布记录

- 从上一正式发布的隔离源码构建，仅更新 `CrmContractSplitProducts_web.vue` 业务组件。通过统一 `frontend-release.py build` 入口显式指定 `server.env.docker`，正式产物与前述预览验证产物完全一致。
- 发布前将旧镜像、旧静态文件、旧版与候选源码及回滚配置备份至 `backups/apps/production-order-new/split-per-unit-release-20261201-071444/`；确认存储为指定 `/dev/sda` XFS，并核对镜像归档 ID。
- 候选镜像在无网络容器中验证 nginx 用户可读取页面与主脚本。候选及上线页面分别通过 12 组阶段回归和工作区保存验证，均由 Mock API 与网络守卫隔离，未写生产测试业务数据。
- 前端容器健康，公网和本机网关的 3 个构建文件摘要一致，匿名业务访问仍拒绝。后端、维护进程、采购对接 worker、数据库的容器 ID、镜像和启动时间保持；前端环境、资源限制、挂载、网络地址保持。
- 正式镜像为 `mj_program/production-order-new-frontend:split-per-unit-20261201-071444`，ID 为 `sha256:12015986e30085de8246482afd7cbe64df6bacc420db1127d80838968a1ec0c2`。App manifest、持久运行配置和 `:server` 标签均已同步。
- 发布证据：`.codex-artifacts/order-split-per-unit-release-20261201-071444/`，包含 `published.json`、`live-check.json`、`source-scope.json`、候选／正式浏览器报告和网络守卫记录。

回退使用上述备份的 `rollback.private.json` 恢复原前端镜像，并恢复当前运行配置和 App manifest 中的前端镜像字段；不回灌数据库或覆盖其他应用变更。
