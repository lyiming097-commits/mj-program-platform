# 采购嵌入协议 v1（2026-11-20）

发布状态：2026-11-20 15:23:43（北京时间）生产排程侧嵌入支持已正式发布；采购承载页仍待采购 App 自身发布。本次没有更新采购。见[正式发布记录](deployment-calendar-20261120.md)。

生产排程为采购提供同源页面 `/production-scheduling/workshop-scheduling/?embed=procurement&embedInstance=<实例>&apsView=tasks|gantt`。采购只承载一个 iframe，生产排程维护所有页面、业务 API、数据和权限；没有业务源码跨 App 导入、数据同步、采购账套过滤或权限继承。

## 页面行为

- 嵌入模式隐藏生产排程顶栏、侧栏及相应留白，仍使用原任务列表和甘特组件、详情、表单、草案、拖动、校验、发布及反馈。小于 768px 的 iframe 继续使用这两个桌面视图；普通独立入口及门户嵌入保持原有终端判断。
- 查询权限仍为生产排程自己的白名单及后端授权。有效代理身份独立核验；登录失效通知采购外层恢复登录，不在 iframe 内打开 Auth。
- 前往工艺、配置、原排单等其他生产页面时独立打开正式地址，去掉嵌入控制参数并断开 `opener`。不限制原业务操作的服务端版本、幂等、并发和审计规则。

## 消息约定

所有消息均使用 `postMessage(payload, location.origin)`。公共信封：

```json
{"type":"mj.procurement.scheduling","version":1,"instanceId":"每次挂载的 UUID","kind":"…"}
```

接收方同时校验准确的 origin、实际父／子 window、协议版本和 iframe 实例。生产排程发出的所有消息带递增正整数 `sequence`；采购拒绝旧序号和旧实例。RPC 命令带递增正整数 `requestId`，结果原样关联该编号；生产排程串行处理命令、复用进行中及最近 100 个已完成结果，拒绝过期编号。协议不传登录令牌，不执行任意地址或 API 命令。

| 方向 | kind | 内容及用途 |
| --- | --- | --- |
| 采购 → 排程 | `connect` | 建立 v1 连接 |
| 排程 → 采购 | `connected` | 握手完成，随后发送状态 |
| 排程 → 采购 | `state` | `{status, dirty, busy}`；status 为 initializing／ready／denied／error／auth |
| 采购 → 排程 | `state` | RPC 重新读取状态 |
| 排程 → 采购 | `navigate` | 请求同源任务列表／甘特地址，采购拥有浏览器历史 |
| 采购 → 排程 | `navigate` | RPC 导航；只允许精确的排程工作台路径及 tasks／gantt；子页仅 replaceState |
| 采购 → 排程 | `prepare-leave` | RPC，`discard:boolean`；再次核对加载、提交及草稿，必要时调用原 discard，冻结交互后确认 |
| 采购 → 排程 | `resume` | RPC，继续当前页面交互 |
| 采购 → 排程 | `suspend` | RPC，外层确认打开时暂停交互 |
| 排程 → 采购 | `result` | `{requestId, ok, message?}`；失败不执行外层离开 |
| 排程 → 采购 | `auth-required` | 由采购外层恢复登录 |

采购 URL 白名单为 `apsView`、`apsWorkshop`、`apsState`、`apsQ`、`apsPage`、`apsRiskPage`、`apsSize`、`apsStart`、`apsEnd`、`apsPlan`、`apsSchedule`、`apsExecution`、`apsPriority`、`apsLocked`、`apsRisk`、`apsMetric`、`apsSort`、`apsGroup`、`apsDueStart`、`apsDueEnd`、`apsFocus`、`apsZoom`、`apsPoolSort`、`apsColumns`、`apsSheet`、`apsSheetKind`、`apsTaskMode`、`apsMaster`、`apsMasterPage`、`apsMasterSize`、`apsMasterScope`、`apsCalendarView`、`apsCalendarDate`。单值上限 1000 字符，非法视图归一为 tasks；旧采购排单参数不恢复历史业务。

2026-11-26 补齐导航状态，仍使用协议版本 1；两端须配套更新前端，旧版本会过滤新增字段。新增字段的取值契约如下，无效值直接移除，不扩大业务 API 或授权范围：

| 字段 | 用途与有效值 |
| --- | --- |
| `apsTaskMode` | `master`／`sheet`，分别为总任务及任务单；缺省采用原页面默认的总任务 |
| `apsMaster` | 总任务详情 UUID |
| `apsMasterPage` | 子单页码，正十进制安全整数 |
| `apsMasterSize` | 子单每页数量，`20`／`50`／`100` |
| `apsMasterScope` | 关联甘特的总任务 UUID 范围，仍由后端独立校验可见性 |
| `apsCalendarView` | `week`／`fortnight`／`month`／`custom` |
| `apsCalendarDate` | 有效的 `YYYY-MM-DD` 日期，保留甘特时间定位及前后时间段切换 |

手动切换采购外层“任务列表／甘特排程”时清除旧总任务详情、子单分页、子单明细及关联甘特范围；任务单查看方式和日历选择可保留。总任务详情中的“查看关联甘特”通过原导航消息保留指定范围。刷新和浏览历史均按 URL 恢复。

## 离开与兼容

外层导航、页签、退出、退出代理及浏览器历史均经过采购已有未保存确认。确认放弃之后仍需等待排程重新检查并清理草稿、返回回执；提交中和初始化中拒绝离开。RPC 8 秒无响应时保留当前状态、提供重连；首次握手 15 秒失败时显示“生产排程嵌入功能尚未就绪”，隐藏 iframe 并提供重试和独立打开，允许离开尚未建立的旧版本。身份改变重建 iframe，旧响应不能继续原离开动作。

刷新和关闭页签仍使用浏览器 beforeunload 保护。子页面自身的业务确认继续使用生产排程原逻辑。两应用不新增业务 API、模型或迁移。

## 预览和正式发布

先更新两应用统一预览；预览使用生产 API 和真实白名单，不写测试数据。模拟写入在临时 PostgreSQL/API 完成。用户确认后先发布生产排程嵌入能力，再发布采购承载页，并按各 App 规则合并其待发布版本及所需服务。发布前核实指定新盘，备份源码、配置、数据库、权限与运行镜像。失败回退对应配套版本，保留真实业务数据；采购退役 APS API 仍保持关闭。
