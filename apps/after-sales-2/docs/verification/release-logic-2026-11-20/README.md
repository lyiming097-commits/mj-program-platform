# 售前逻辑正式发布验证

2026-11-20 11:35:33（上海时间）上线成功。[正式发布说明](../../logic-unification-release-2026-11-20.md)包含范围、异常处理、备份及回退边界。

| 检查 | 证据 |
| --- | --- |
| 实际发布、镜像及其他99容器未变 | [deployment.json](deployment.json) |
| 四服务健康、正式标签和指针一致、发布后错误模式检查 | [post-release-check.json](post-release-check.json) |
| 生产只读详情、节点、任务能力、十类成果、等级及自审 | [production-capabilities.json](production-capabilities.json) |
| 0037已应用 | [production-migration-state.json](production-migration-state.json)、[后端启动](backend-startup.log) |
| 公网18项检查及274个资源哈希 | [production-http.json](production-http.json) |
| 备份、源范围和镜像差异 | [backup-validation.json](backup-validation.json)、[32文件清单](approved-changes.json)、[backend-image-difference.json](backend-image-difference.json) |
| 325项隔离PostgreSQL测试 | [测试摘要](candidate-backend-tests.json)、[完整日志](candidate-backend-postgres.log) |
| 模型检查及0036至0037升级 | [模型](candidate-model-check.log)、[升级](isolated-migration-upgrade.log) |
| 实际dist项目管理27场景 | [candidate-dist-browser.log](candidate-dist-browser.log)中的项目管理父测试；同文件保留新逻辑初轮视口失败，最终结果见下一行 |
| 实际dist新逻辑10、自审4场景最终通过 | [新逻辑](candidate-logic-dist-browser.log)、[自审](candidate-self-review-dist-browser.log) |
| 保留断言的实际dist测试适配 | [dist-test-adapter.json](dist-test-adapter.json) |
| 统一构建、公开配置及275文件候选Nginx检查 | [构建](frontend-build.log)、[配置](frontend-config-check.json)、[静态检查](candidate-static-integrity.json) |

未进行真实用户生产写入闭环；生产只读验证和隔离写入测试分开记录，未发送催办。真实数据库dump、附件、私有Compose及第一次回退完整证据仅放在新盘发布批次，不随文档复制。

[开发业务覆盖及模拟截图](../logic-unification-2026-11-19/README.md)保留原日期记录，不将历史“未发布”误读为当前状态。
