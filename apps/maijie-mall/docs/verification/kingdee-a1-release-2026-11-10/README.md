# 金蝶代码补齐 A1 正式发布

发布时间：2026-11-10T10:38:40.220841+08:00（Asia/Shanghai）。[正式商城入口](https://oa.hzmaijie.com:4433/maijie-mall/)。

产品销售和项目销售的“直接录入”Excel 模板新增文本格式的“金蝶代码”列。仅在 A1 单价为空时按完整代码查找商城同步的产品档案价格；已填 A1（包括 0）保留。名称、型号、参数及报价继续使用 Excel 内容。代码对应多个产品、找不到产品或没有可用价格时提示工作表和行号，并保留原草稿。

发布前与上一正式版本核对，商城待发布运行代码仅 views_sales.py，另包含对应回归测试。前端及依赖内容一致。正式后端镜像复用既有依赖，并按标准 Dockerfile 顺序覆盖商城源码、平台鉴权模块、凭据加载文件及可执行启动脚本；保持原环境变量、挂载、网络、健康检查和重启策略。无数据库迁移。

最终镜像通过默认容器入口的启动及文件凭据加载检查；在隔离 PostgreSQL 中通过 69 项方案导入、方案模板和工作草稿并发测试，Django check、迁移遗漏检查通过。测试没有连接生产业务服务。日志中测试结束后的后台 CRM 刷新线程存在合成用户已被测试清理的提示，测试断言全部通过。

上线后后端健康，公网就绪接口 200，匿名身份和模板下载接口均 401。线上源码 SHA-256 与发布快照一致，迁移状态不变；使用真实产品档案做只读核对，确认按代码取得 A1，并保留手填价及 0，没有写入生产业务数据。前端内容和其他运行容器保持不变。

发布过程中凭据加载文件覆盖和启动脚本执行权限检查曾触发自动回退；原版本均恢复健康。修正构建顺序及脚本权限后，以最终镜像重新通过默认入口及全部回归，再成功发布。运行记录保留在 `/usr/local/mj_program_platform/.runtime/mall-kingdee-a1-release-20261110-023110`。

证据：[上线检查](checks.json) · [69 项后端测试](backend-tests.log)。

发布前数据库备份已通过 pg_restore 归档目录校验，并保存回退镜像与源码；路径、大小和 SHA-256 见上线检查记录：

- 数据库：`/usr/local/mj_program_platform/backups/apps/maijie-mall/kingdee-a1-20261110-023110/database.dump`
- 回退镜像：`/usr/local/mj_program_platform/backups/apps/maijie-mall/kingdee-a1-20261110-023110/previous-backend-image.tar`
- 源码：`/usr/local/mj_program_platform/backups/apps/maijie-mall/kingdee-a1-20261110-023110/source.tar.gz`
