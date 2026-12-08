# 登记预采购库存列（2026-12-02）

正式状态更新：2026-12-02 10:51:14（北京时间）已随 `all-pending-20261202-022611` 配套发布采购前后端及worker，后端能力已上线；统一预览继续连接正式API。见[正式发布记录](deployment-procurement-commerce-all-pending-20261202-022611.md)。以下开发阶段记录保留原验证上下文，旧“未发布／待配套”描述由本条替代。

桌面“登记预采购”已拆分数量展示，顺序为“任务需求 → 库存 → 库存抵扣 → 额外备库数量”。“库存”是只读可用库存，复用现有实时仓储快照的 `freeQuantity` 及全公司库存范围，支持数值范围表头筛选。

## 数据与交互

- 按当前 BOM 明细 ID 读取快照；不使用草稿中默认的零值替代缺失数据。有效零库存显示 `0`，未就绪、读取失败、快照行或数量缺失显示 `—`。
- 同物料多行各自展示库存快照，实际抵扣仍使用原 `partsStockPlan` 共享预算；库存、抵扣和登记数量保持不同含义。
- 刷新复用原库存请求与错误重试，保留勾选、额外备库和需求日期；只展示、筛选不会增加接口请求或登记业务。
- 768px 起使用桌面新列；更窄窗口保留原合并数量列，隐藏新列时清除对应筛选，保留登记草稿。窗口监听随组件卸载移除。
- 沿用现有 `DataTable`、单位和数量精度；横向浏览限于表格内部。公共 API、数据库和后端业务规则没有调整。

## 验证方式与证据

浏览器使用隔离源码、本地 Vite 和完整拦截的测试 API，不向生产写入数据；覆盖 1440、1024、768px 桌面与 390px 原布局。库存用例覆盖零值、六位小数、库存充足／不足、同物料预算、范围筛选、加载失败、缺失数据及重试保留草稿；原有登记、筛选、未保存保护和虚拟表回归一并执行。

| 检查 | 结果 |
| --- | --- |
| 库存抵扣与表头筛选单元测试 | 20 项通过 |
| 浏览器整轮 | 17 项通过、1 项隔离页面启动超时，见[整轮日志](evidence/prepurchase-inventory-20261202/browser-unique-final.log) |
| 失败项定向复验 | 旧后端兼容场景 1 项通过，15 项未选中；最终覆盖 18 个唯一通过场景，见[复验日志](evidence/prepurchase-inventory-20261202/browser-fixture-recheck.log) |
| 显式生产配置隔离构建 | 通过；保留现有大体积 chunk 提示，见[构建日志](evidence/prepurchase-inventory-20261202/build-final.log) |
| 统一预览 | 服务 active，实际编译模块包含库存快照与筛选逻辑，匿名入口 HTTP 401 |

截图：[1440px](evidence/prepurchase-inventory-20261202/inventory-1440.png)、[1024px](evidence/prepurchase-inventory-20261202/inventory-1024.png)、[768px](evidence/prepurchase-inventory-20261202/inventory-768.png)。汇总见 [verification.json](evidence/prepurchase-inventory-20261202/verification.json)。

隔离构建通过平台统一入口显式指定 `server.env.docker`，只传入已声明的前端公开参数，不复制完整生产环境或 Secret。源码快照、原文件及构建／复测日志保存在 `backups/apps/procurement-management/prepurchase-inventory-20261202-011659/`；写入前已运行 `scripts/check-backup-storage.py backups`，四分支备份存储池核验通过。

首次浏览器启动的默认 `/usr/bin/chromium` 不存在，改用测试工具已支持的 `CHROMIUM_PATH` 指向本机安装的 Chromium。测试中修正了数量单位间空格、相对行定位及忙碌按钮定位；隔离页面地址改为逐次唯一。初次失败日志保留于上述备份目录，不计入最终通过数。整轮仍发生过隔离页面未挂载、正文为空的启动超时，此时尚未进入被测业务；该现象未确认根因，不能将唯一页面地址表述为已解决全部夹具问题，实际复测结果在汇总中单列。

## 交付与边界

[统一前端预览](https://oa.hzmaijie.com:4433/__preview/start?app=procurement-management) 读取当前工作区新组件；服务健康、编译模块内容及匿名登录边界已核对，真实登录、业务权限和正式 API 保持原契约。

尚未正式发布；待用户确认预览后，按采购应用既定流程统一发布。未使用真实登录身份执行生产登记验收。本次无新增业务技术债务或临时业务方案，窄桌面继续沿用表格内部横向浏览；隔离夹具的偶发启动问题作为验证边界保留，未将复测通过等同于根因修复。
