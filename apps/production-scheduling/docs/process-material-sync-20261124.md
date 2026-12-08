# 自制物料同步与工艺工时待维护清单

本轮为候选交付，**没有正式发布，没有向生产库同步或写入测试物料**。桌面工艺工时改为产品档案自制物料维护目录；手机仍使用原工艺配置页。统一预览继续连接正式 API：[生产排程预览](https://oa.hzmaijie.com:4433/__preview/start?app=production-scheduling)。配套后端未发布时，新清单明确显示接口尚未发布，不以旧 44 条冒充同步结果。

## 已实现

- 生产排程直接通过产品档案官方 `/api/internal/product-catalog/materials/` 同步，不经过采购，不引用产品档案业务源码或连接其数据库。产品档案仅为 `production-scheduling-backend` 增加服务读取资格及目录版本／数量响应；不返回价格、来源工时及仓储专有科目。
- 来源物料按产品档案 ID 唯一保存。只将未删除、未废弃的自制物料纳入默认范围；转外购、删除、废弃及恢复通过增量窗口识别。停用来源保留原工艺和业务关联，可在“启停状态 → 全部／已停用”查询。
- 初次全量，此后每 10 分钟增量；页面“立即同步”和“同步记录 → 重新全量核对”异步排队。独立 `production-scheduling-material-worker` 不阻塞生产回传 worker。
- 每页最多 500 条，时间窗口及签名游标固定。分页暂存成功后，完整校验数量、目录版本、字段、顺序和唯一身份，再原子提交。网络失败保留暂存和游标，一分钟后重试；目录变化重读，最多三次。其他失败保留上次成功目录及水位。手动与自动同步共用数据库锁及租约，失去租约的旧执行者不能提交。
- 按编码与单位复用本地工艺物料；来源缺单位且同编码只有一个本地物料时复用其单位。多个本地单位不自动合并。缺单位物料仍完整进入清单，不创建空单位 Item。
- 本地补单位仅写生产排程，记录维护人、时间和版本。来源单位补齐且一致时解除提示；不一致或编码变化时标记“需核对”，暂停受影响配置的新任务自动匹配。重新确认仅重新关联目标编码／单位的 Item，不改写旧 Item、旧工艺或历史任务，不进行单位换算或复制工时。
- 状态按“需核对 → 待补单位 → 未配置工艺 → 待补工时 → 已维护”判定。已维护要求启用的非空路线且各工序至少有一种有效人时；允许保存缺工时路线。启停独立展示。
- 表头搜索／状态／来源／启停筛选、数据库分页 20／50／100、URL 条件及历史恢复、旧 `item` 定位链接保留。列表、详情及同步状态分别读取；打开详情不重新请求列表。同步完成只刷新目录，不覆盖工艺草稿。单位核对、离开及历史导航沿用未保存保护；401／403 清除旧内容。

## 接口

浏览器接口均要求当前有效身份与既有生产排程白名单；继续执行对象、版本及审计规则。

| 方法与路径（前缀 `/api/production-scheduling`） | 契约 |
| --- | --- |
| `GET /settings/process-materials` | `q、status、source、availability、page、pageSize`；返回原分页格式。`status=unit/route/hours/ready/review`；`source=archive/local`；`availability=active/inactive/all`，默认 active。 |
| `GET /settings/process-materials/{key}` | `key=archive:{产品档案ID}` 或 `item:{本地UUID}`；返回来源资料、本地关联和原工艺编辑 payload。 |
| `PUT /settings/process-materials/{key}/unit` | `{expectedVersion, unit}`；仅来源物料可维护。版本冲突 409；来源有单位时必须确认该单位。 |
| `GET /settings/process-material-sync` | 最近成功时间、当前运行 ID、600 秒间隔和最近十次运行；含数量、读取进度、尝试次数、结果和错误。 |
| `POST /settings/process-material-sync` | `{operationId, mode: incremental/full}`，202；运行中合并请求，同操作号重复返回原结果，不同步等待网络。 |
| `PUT /settings/process-routes/{itemId}` | 原字段、版本及接口保留；工艺、工时与领料归属仍由生产排程维护。 |

URL 使用 `pmQ、pmStatus、pmSource、pmAvailability、pmPage、pmPageSize、material`；原 `item` 参数继续兼容。数量及人时保留六位小数契约。

## 迁移与安装顺序

增量迁移 `0012_process_material_catalog` 只增加来源目录、同步状态、运行记录、暂存分页四张表，不迁移或重写原 Item／工艺／历史执行数据。产品档案无需结构迁移。

正式发布须另行确认，先按平台规范完成新盘备份。发布顺序为：产品档案配套后端 → 生产排程后端迁移 → 前端及独立目录 worker。worker 与生产排程后端必须使用同一候选代码版本；不能只添加新 worker 并沿用不含 `sync_process_materials` 的旧镜像。现有 manifest 的镜像引用未切换，正式发布时须统一替换配套引用，不直接将整个工作树打包上线。

worker 命令为 `python manage.py sync_process_materials --watch`，单轮可省略 `--watch`。服务共用生产排程自己的数据库／Django 凭据及 Auth 服务身份，通过 `mj_services` 网络读取产品档案；不传用户令牌。可选覆盖 `PRODUCT_ARCHIVE_INTERNAL_URL`，默认官方服务地址。凭据沿用 `AUTH_SERVICE_INTROSPECTION_SECRET_FILE`，不在源码、前端或文档存放真实值。

配套接口及服务鉴权更新成功后，才启动正式 worker 的首次全量；以同步运行记录的成功、完整数量及待核对数为准。计划核对口径是 11,778 条有效自制、10,805 条缺来源单位，这些数字不是本次已导入生产的结果，正式读取时可能已变化。

回退时先停止目录 worker，恢复旧前后端镜像，保留新增表及水位。旧镜像忽略新增表，本地新建工艺物料仍保留。**生产回退不逆向迁移删除目录及审计记录**，不批量删除同步产生的 Item；恢复新版后先核对运行及水位，再继续。隔离环境已验证首次安装、重复 migrate 和 `0012 → 0011 → 0012`，该逆向操作仅用于空隔离安装验证。

## 验证与证据

| 检查 | 结果 |
| --- | --- |
| 冻结候选后端 PostgreSQL 全业务 | 146 项通过，包含采购来单、工艺、执行、APS、材料、权限和并发。后续边界微调单独重跑 14 项。 |
| 产品档案官方读取 | 7 项通过，覆盖原调用方兼容、删除标记、签名范围、生产服务目录完整性及服务拒绝。 |
| 两 App HTTP＋两套独立 PostgreSQL | 11,778 条有效自制，10,805 条缺来源单位，原 44 条复用；重复全量无新增；增量覆盖补单位、转外购、删除及恢复。Auth 验证端使用隔离 HTTP 夹具，业务 feed／客户端及数据库真实运行。 |
| 同步性能 | 首次读取 11,780 条来源（含 2 条不在有效范围的记录），完整提交约 6.046 秒；重复全量新增 0、未变 11,778；增量读取 4 条。两次全量及一次增量共 49 次读取、49 次服务身份检查、5,473,969 字节，每页不超过 500。 |
| 数据库分页 | 20／100 条均为 2 次目录 SQL，分别约 41.4／55.8 ms；不包含用户授权与网络耗时，不作生产环境延迟承诺。 |
| 新目录浏览器（6 项通过） | 1440×900、1024×768；状态完整可读、单外框、仅表内横滚、补单位、六位人时、409 草稿、焦点归还、URL、防抖、独立重试、同步不覆盖草稿、撤权清除。 |
| 原有页面浏览器 | 16 项通过；八视图、无闪黑、导航／历史草稿保护、工艺维护、初始化、白名单与身份切换、390×844 报工及附件上传下载。 |
| 构建及规范 | 显式 `server.env.docker` 的隔离源码构建成功；24 个 manifest 通过（跳过 Secret 文件检查）；App 独立性检查通过；候选镜像迁移一致性及后端检查通过。 |

机器证据、构建日志及截图保存在 [evidence/process-material-sync-20261124](evidence/process-material-sync-20261124/)。代表截图：[1440 桌面](evidence/process-material-sync-20261124/materials-1440.png)、[1024 桌面](evidence/process-material-sync-20261124/materials-1024.png)、[单位与冲突草稿](evidence/process-material-sync-20261124/unit-hours-conflict-1440.png)、[手机原页面](evidence/process-material-sync-20261124/mobile-original-390.png)。HTTP 验证可用 `backend/tests/verify_process_material_http.py` 在两套新空隔离数据库重跑，源端夹具位于产品档案 `backend/scripts/process_material_feed_fixture.py`，不注册为业务路由。

## 候选与未完成边界

候选标签统一为 `process-material-sync-20261124-candidate`：`mj_program/production-scheduling-backend`、`mj_program/production-scheduling-frontend`、`mj_program/product-archive-backend`。实际镜像 ID 与源码摘要见证据 `candidates.json`。后端依赖沿用已部署 `task-sheet-handoff-20261124-0340`；产品档案仅覆盖必要官方读取模块；前端来自本轮正式配置隔离构建。没有启动或替换正式容器。

工作区同时新增了其他任务的 `master_tasks` 模型且检查时尚无配套迁移，因此原工作区的全量迁移检查一度失败。该目录及其注册只从**本轮隔离候选**排除，工作树原文件保留；冻结候选检查通过。不能以本轮结果宣称并行中的其他改动已验收，后续整体发布须重新整合。

未完成项是用户明确保留的正式发布、真实服务凭据／撤权与部署网络核验、正式首次全量数量核对和真实用户预览确认。这些是发布前条件（P1），没有使用临时授权、旧权限降级、空单位占位或历史事实改写；本轮无新增已知业务实现技术债务。正式首次全量应核对实际数量及 44 条复用／歧义清单，确认后再开展批量工时维护。
