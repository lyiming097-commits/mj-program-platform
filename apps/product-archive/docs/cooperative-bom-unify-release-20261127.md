# 产品档案阶段表格及合作设备 BOM 统一正式发布

2026-11-27 17:48:08（北京时间）正式发布完成，前后端版本 `cooperative-bom-unify-20261127-093153`。正式入口为 https://oa.hzmaijie.com:4433/product-archive/ ，统一预览继续读取同一真实API。发布状态以[最终成功记录](evidence/cooperative-bom-unify-20261127/publication-status.json)的 `published: true` 为准。

## 发布范围

本次一并发布此前待上线的阶段表格、身份选择、两阶段备注，以及合作设备价格字段归并。

- 价格修改主列表仍为一行一条流程、每流程包含多个产品；宽抽屉改为一产品一行的紧凑分组表格，产品、备注说明及操作冻结，价格表头和金额不换行。
- 进度条统一为“BOM核定 → A0确定 → 价格发布”，显示发起阶段选择、箭头及前序灰态；兼任人员可选择当前有权限的发起身份，保存保留选择，提交重新校验。BOM核定和A0确定发起均提交到A0确定，价格发布身份发起直接进入价格发布；每个应经过的阶段仍需明确审批。
- BOM核定显示至BOM，A0确定显示至A0，价格发布显示全部价格字段。BOM备注及A0备注分别保留并向后流转，价格发布查看两份备注；A0审批动作和自己的备注同事务保存，失败保留输入。
- 合作设备与自制设备使用同一标准价格字段及接口，新建默认A0系数为 `1`，此时A0精确等于BOM，例如 `1234.56 → 1234.56`。原有非1系数和后续价格链规则保留。
- 76条原导入独立A0金额已复制到标准BOM，系数设为1，当前产品旧key清理完毕；“A0基础价／修改后A0基础价”两列及卡片摘要移除。当前产品、流程及内部目录／价格接口不再使用独立定价来源，旧审计保留。

详细契约见[阶段表格、身份及备注](price-change-flows-table-stages-20261127.md)和[合作设备价格字段规则](cooperative-bom-a0-default-20261127.md)。手机入口保持现状，原有产品域、字段权限、冲突核对、未保存保护及原子发布继续生效。

## 版本及迁移

| 项目 | 发布结果 |
| --- | --- |
| 后端镜像 | `mj_program/product-archive-backend:cooperative-bom-unify-20261127-093153` |
| 前端镜像 | `mj_program/product-archive-frontend:cooperative-bom-unify-20261127-093153` |
| 前后端上一版本 | `price-change-flows-20261127-035108` |
| 发起身份迁移 | `0091_price_change_entry_stage`，已执行 |
| 价格归并迁移 | `0092_cooperative_a0_to_bom`，已执行并提交 |

候选采用上一正式源码／镜像基线，只叠加本轮产品档案文件，共享包沿用上次正式版本，保留工作区其他修改。仅更新产品档案前后端两容器，数据库容器保持原样；其他114个现存容器的ID及镜像均未变化，manifest及runtime仅同步这两项镜像引用。

## 验证结果

- 候选后端镜像在无网络、未挂载生产Secret的隔离环境执行 **213/213项通过**；相关前端源码单元测试 **50/50项通过**。
- 使用统一前端构建入口、明确的 `server.env.docker` 和冻结源码完成生产配置检查及构建。前端镜像34个文件与候选dist一致，包内旧字段引用为0；后端叠加文件与冻结源码一致。
- 未改写的正式编译入口定向浏览器验证 **6/6项通过、0失败**，其余18项按名称未选，耗时42.15秒。覆盖配置、多产品双审与整批发布、宽屏表格、隐藏A0后的A1显示、兼任三身份选择、合作设备精确A0发布；浏览器业务API仅访问独立SQLite夹具，未注入源码、未向生产提交测试业务写入。正式入口没有开发用 `window.testApp`，生成的smoke仅省略合作设备用例那一段内部归一化钩子断言，原源码用例不变，其他UI与隔离API断言全部保留。
- 生产迁移逐项核对全部 **1086条产品** 自动价格和A1手工价均保持一致；其中 **76条迁移、1010条产品原样保留**，当前旧key剩余 **0条**。新增维护审计、BOM变化及说明各 **76条**，原历史及无关表不变；76条真实详情／列表／内部目录序列化通过。上线后只读全表复核与已提交迁移完全相等。
- 公网 **3个HTML入口** 保持 `no-store`，**33个静态资源** 与候选完全一致；bootstrap、流程设置及流程列表匿名请求均为 **401**。前端、后端和PostgreSQL均健康，重启次数均为0。
- 统一预览管理进程健康，应用源码与本次冻结版本一致，仍调用真实业务API；匿名访问返回302并跳转Auth，未改变登录权限或用真实账号进行业务测试写入。

安全证据见[发布状态](evidence/cooperative-bom-unify-20261127/publication-status.json)、[候选后端回归](evidence/cooperative-bom-unify-20261127/backend-validation.json)、[正式产物浏览器](evidence/cooperative-bom-unify-20261127/compiled-smoke.json)、[生产迁移](evidence/cooperative-bom-unify-20261127/production-migration.json)、[公网核对](evidence/cooperative-bom-unify-20261127/public-verification.json)、[预览核对](evidence/cooperative-bom-unify-20261127/preview-verification.json)、[上线后数据库复核](evidence/cooperative-bom-unify-20261127/post-activation-database-verification.json)、[服务健康摘要](evidence/cooperative-bom-unify-20261127/final-health-summary.json)。

最终核查曾因其他任务清理 `/focused_elbakyan` 临时容器导致批量inspect失败，发布脚本保留候选，未执行数据回滚。后续只读全表核对统一使用UTC，并以真实换行分隔SQL导出的JSON记录，结果与已提交迁移完全相等；同步manifest及runtime镜像引用后完成最终验收。原中断记录保留在本轮备份证据中，不代表最终发布失败。

## 备份及回滚

备份目录：`backups/apps/product-archive/cooperative-bom-unify-20261127-093153/`，实际存储于新盘 `/data/disk1/backups/mj_program_platform/`。写入前确认底层为 `/dev/sda`、XFS、UUID `b6a8a116-d267-4755-b300-758729d7750b`。保留切换前 `previous/cutover-database.dump`、原镜像归档、冻结源码及每服务私有部署／回滚Compose；数据库归档可读取验证已通过，切换前归档SHA256为 `cf8d106ac49bd2f38f031a4287efa2c5c7f5533333279e9fdefc0dacde6d75f7`。未修改附件。

0092不支持无条件反向执行。只回切旧镜像会使用旧取整规则重新计算迁入BOM的金额，必须将数据与镜像配套恢复；无业务新写入时可在停写窗口恢复切换前归档，若已有后续维护则先核对审计before／after再定向恢复，禁止用旧备份覆盖后续数据。0091新增字段及约束可保留。私有Compose、原始生产记录及Secret仅在受保护备份目录中保留，不复制到应用文档。
