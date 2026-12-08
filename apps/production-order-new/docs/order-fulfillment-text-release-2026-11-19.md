# 履约信息文本化正式发布

已于 2026-11-19 16:32（北京时间）正式部署。入口：<https://oa.hzmaijie.com:4433/production-order-new/#/orders>。

## 发布范围

仅替换 `production-order-new-frontend`，包含已预览确认的 4 个前端运行文件：合同表单、保存载荷、必填校验及履约文本辅助函数。质量与质保、付款约定直接编辑文本，删除“修改合同”弹窗入口；保存、预览和导出使用同一份文字，并兼容历史条款覆盖。字段与条款对应见 [履约信息文本化](order-fulfillment-text-2026-11-19.md)。

沿用上次正式发布的隔离源码作为基线，仅覆盖本次已审定文件。未部署后端测试文件、工作树中其他功能或共享组件修改。生产订单后端、维护进程、数据库以及 CRM、Auth 和网关容器 ID、镜像均保持不变，无数据库迁移。

## 构建与验证

- 使用 `scripts/frontend-release.py check/build --app production-order-new --env-file server.env.docker`，构建指定本次隔离源码。未向前端目录复制生产环境或 Secret。
- 候选及正式公网版本各通过 5 组浏览器检查：合同载荷、必填及文本保存/回显/历史条款/预览一致性、工作区保存、项目客户及开户行、合同金额初始化。业务 API 全部模拟并阻断漏网请求，未创建真实测试订单或客户。
- 复用修改阶段已完成的当前生产后端镜像隔离测试证据：451 项中 449 通过、2 项跳过；本次后端运行代码未改变，证据记录测试文件哈希及镜像 ID。
- 全部新静态资源与本次构建逐字节一致，旧入口脚本仍可访问；前端健康、Nginx 配置、后端就绪及迁移计划检查通过。未登录业务接口仍返回 401。
- 发布前后只读核对 67 张表，行数差异 0 张；3 份历史附件的路径及哈希保持一致。
- 平台 23 个应用清单检查通过，跳过 Secret 文件检查。

## 镜像、备份和回滚

前端镜像：`mj_program/production-order-new-frontend:fulfillment-text-20261119`，并同步 `:server` 标签。

镜像 ID：`sha256:d28917b1fb9b38649ae1a72535d781a82fcf7de224e62e8169223e432e52d342`。

备份目录：`backups/apps/production-order-new/fulfillment-text-release-20261119/`，实际存储于新盘 `/data/disk1/backups/mj_program_platform`，已确认 `/dev/sda`、XFS 及指定 UUID。包含切换前数据库备份、附件、旧前端镜像、前后源码、私有运行配置和校验清单。数据库备份经 `pg_restore --list` 验证，附件归档完整性检查通过。

切换使用平台互斥锁，保留原环境、挂载、网络、IP 和健康检查；备有仅作用于前端的 `rollback.private.json`。本次部署全部验证通过，未执行回滚。私有运行文件不对外展示。

证据目录：`.codex-artifacts/order-fulfillment-text-release-20261119/`，含构建、候选与线上浏览器日志、截图、`verification.json`、`data-verification.json`、`published.json` 以及回滚脚本。
