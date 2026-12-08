# 预采购登记卡片对应业务清理

2026-11-18：在桌面卡片精简之后，取消预采购登记的人工负责人、人工登记日期、整单备注及附件写入能力，补齐后端行为。历史登记与附件继续只读保留。

## 业务与清理范围

- 新预采购登记的经办人、创建人均取 `ctx.user_id`（代理时为有效的被代理身份）；登记日期取服务端业务时区日期。账套继续取原任务/BOM，不接受客户端指定账套。
- `PreparationInput` 对预采购取消负责人和登记日期的必填；其他备料类型维持原必填及有效人员校验。共用请求结构仍接受旧字段，以保留已有命令签名及重试兼容；新登记忽略旧负责人、日期、整单及复制到物料的备注，不再执行指定登记负责人的目录校验。
- BOM 到预采购登记不再传递负责人字段；`prepurchase_registration.register` 直接使用有效身份，并移除来自登记卡片的备注写入。既有预采购调整原因不被本轮登记覆盖。
- 共用历史登记修改服务对所有零部件采购登记返回 `PRE_PURCHASE_METADATA_READ_ONLY`；附件服务同样阻止向原登记节点及历史修改节点补充附件，包含只预留库存、没有生成预采购余额的登记。
- 桌面和手机预采购均删除人工登记信息输入与历史编辑入口。草稿、物料明细和请求不再组装上述字段，也不再执行预采购附件上传。手机原逐行数量、日期、说明和布局保留。
- `features.prePurchaseRegistrationSimplified` 在 bootstrap 与 `access/me` 返回；预览连接缺少标识的旧后端时显示配套更新提示并阻止登记，网关也独立阻止写请求。
- 不删除共用备料表、账套关系、登记人审计字段或历史附件；成品采购、库存和生产仍使用其维护能力。预采购数量调整、取消原因、采购单和合同自己的备注/附件能力继续使用原规则。

## 验证

所有模拟写入均在隔离 API、隔离 PostgreSQL 或内存数据库中执行，不写生产数据。PostgreSQL 容器仅监听回环地址，测试数据使用内存挂载，不写系统盘。

验证结果：

- 隔离 PostgreSQL 17.4 全部正向迁移完成，42 项后端回归全部通过，覆盖新登记缺省字段、旧入参忽略、代理有效身份、跨日幂等、账套防篡改、撤权、历史只读、全库存覆盖以及其他备料维护。
- 系统检查无问题，`makemigrations --check --dry-run` 无遗漏迁移。
- 379 项前端单元测试、8 项浏览器检查全部通过；覆盖 1440/1024 桌面、390 手机、选择与需求日期、未保存保护、失败重试、提交中保护、旧后端禁止登记、历史只读及同时存在的表格筛选。
- 最终冻结源码通过 `frontend-release.py build --app procurement-management --env-file server.env.docker --source-root ... --out-dir .../dist-final`；未发布构建产物，仅有既有的大分块提示。
- 统一预览服务 active，Vite 返回新版组件及能力保护；最终源码与冻结前端 SHA256 一致。

相关检查入口：

```bash
python manage.py check
python manage.py makemigrations --check --dry-run
python manage.py test procurement_management_api.business_tests.test_prepurchase_metadata procurement_management_api.business_tests.test_prepurchase procurement_management_api.business_tests.test_parts_planning --noinput
npm test
CHROMIUM_PATH=/home/h3c/.cache/ms-playwright/chromium-1228/chrome-linux64/chrome node --test tests/prepurchase-batch-date.browser.test.mjs
```

首轮后端验证发现新增撤权用例误把当前“对象不存在或无权访问”的 `404` 预期写为 `403`；修正测试预期，保持原授权与对象隐藏规则。前端首轮浏览器启动未指定本机 Chromium 路径，补齐后重跑；没有放宽业务校验。

## 预览与发布

统一预览：[采购订单管理](https://oa.hzmaijie.com:4433/__preview/start?app=procurement-management)。前端源码已热更新；预览仍连接生产 API，后端本轮规则待配套发布，因此当前禁止用新版页面提交预采购登记。正式页面、生产镜像和数据库均未切换。

已核实备份目录实际挂载为 `/dev/sda`、XFS、UUID `b6a8a116-d267-4755-b300-758729d7750b`。本轮修改前后源码、冻结前端、显式生产配置构建产物、检查日志和截图保存在 `backups/apps/procurement-management/prepurchase-backend-cleanup-20261118-011715/`。

无模型或数据库结构变化，无新增迁移。无新增业务实现技术债务或临时权限、数据完整性妥协；共用字段和旧命令签名兼容属于仍在使用的契约。待办 P1 为预览确认后配套发布采购全部待发布改动并核验正式 API。旧客户端直接制单分支退役仍归既有 PM-PRE-001（P2），本轮不扩大范围处理。
