# 生产任务单详情 Excel 导出

已完成桌面生产任务单详情的“导出 Excel”及统一后端接口。本次没有正式发布，也没有写入生产测试任务。保留原有手机入口、旧导出接口、草案操作及其他工作树更改。

## 功能

详情固定底栏新增“导出 Excel”。默认下载整张单的全部有效明细，与复选框无关；支持本地制造、装配及采购来单。复用现有四车间标准模板，保留冻结单头、明细、产品交期、预计齐料日、六位数量、换行和公式防护。工艺未配置、执行任务尚未生成、材料服务未接通均不影响导出。

点击后显示“正在导出…”，阻止重复请求；成功保留抽屉及勾选。错误显示在固定操作错误区，允许再次导出；404／405 明确提示接口尚未就绪或单据已无法查看。身份、白名单、当前单据或工作区变化后，旧下载响应作废；同身份会话续期保持兼容。

详情和导出共用单据定位规则。导出只查询冻结数据，在只读一致性事务中物化后再生成 Excel；不调用生产任务投影、BOM、材料联网或跨 App 数据库。原生成器增加可选的有序明细参数，旧调用行为保持不变。接口说明见 [production-sheet-export.md](api/production-sheet-export.md)。

## 验证结果

| 验证 | 结果 |
| --- | --- |
| 后端 PostgreSQL | 46 项通过，其中新增 7 项；四车间、本地制造／装配、采购来单、多批接收、撤回、未配工艺、冻结名称、六位数量、空日期、公式防护、长文本和越权均覆盖。原导出、任务单和延后工艺准备回归通过。 |
| 一致性及只读 | PostgreSQL 非嵌套请求实际检查 `repeatable read` 和 `transaction_read_only=on`；导出 SQL 无 INSERT／UPDATE／DELETE。1 行和 41 行导出的查询次数相同。 |
| 新增下载浏览器测试 | 5 项通过：真实文件及文件名、未选／部分／全选仍整单导出、未配工艺来单、重复点击、失败重试、未就绪提示、身份切换及白名单撤销、布局与手机入口。 |
| 既有浏览器回归 | 任务单 7 项、材料保障及手机附件 6 项、总任务 6 项，全部通过；连同新增测试共 24 项。加入草案、日期办理、409 草稿保留、详情／材料切换和焦点保持可用。 |
| 布局 | 1440×900 和 1024×768 无页面横向溢出，正文滚动后固定底栏仍在视口内；底栏均为 57px，继承原有 flex 换行。390×844 原有页面及附件流程通过，无新增手机导出入口。 |
| 构建与迁移 | `server.env.docker` 显式正式配置、隔离源码候选构建通过；`makemigrations --check --dry-run` 无变更。实现文件与被测候选哈希一致。 |

新增浏览器测试使用独立 PostgreSQL、真实 Django 导出和构建版前端；既有浏览器回归使用独立内存 SQLite。Auth／组织身份为隔离协议夹具，未调用正式用户会话或生产写入接口。

记录见 [evidence/sheet-export-20261124](evidence/sheet-export-20261124/)。示例文件均为隔离测试数据：[本地制造单](evidence/sheet-export-20261124/browser/local-production.xlsx)、[未配置工艺的采购来单](evidence/sheet-export-20261124/browser/received-unprepared.xlsx)。截图：[1440 桌面](evidence/sheet-export-20261124/browser/sheet-overview-1440.png)、[1024 桌面](evidence/sheet-export-20261124/browser/sheet-overview-1024.png)、[滚动后底栏](evidence/sheet-export-20261124/browser/sheet-export-1024.png)、[手机回归](evidence/sheet-export-20261124/materials/mobile-390.png)。

候选目录为 `.runtime/sheet-export-20261124/`，保存隔离源码及构建文件，用于测试和后续发布核对。构建命令：

```bash
python3 scripts/frontend-release.py build --app production-scheduling \
  --env-file server.env.docker \
  --source-root .runtime/sheet-export-20261124/source \
  --out-dir .runtime/sheet-export-20261124/dist
```

## 预览、未完成与回退

[生产排程统一前端预览](https://oa.hzmaijie.com:4433/__preview/start?app=production-scheduling) 跟随工作区前端，并继续连接正式 API。正式后端尚未包含本次新接口，当前预览用于核对按钮与布局，点击导出会显示待就绪提示；完整下载已在隔离环境验收。实际授权用户的预览确认及正式发布尚未执行。

本次没有新增数据库字段、后台任务或迁移，无需初始化和数据回退。确认后配套更新生产排程前后端即可；回退可恢复之前的前后端镜像，旧导出接口始终兼容。正式更新仍须另行完成当时发布范围核对、新盘备份、健康检查及上线验证，本轮不触发部署。

没有新增已知技术债务或临时业务降级。未完成项仅为用户预览确认和正式上线；唯一当前使用限制是正式 API 尚未发布新接口。建议优先核对预览布局及示例文件，再安排前后端配套发布（P1）。
