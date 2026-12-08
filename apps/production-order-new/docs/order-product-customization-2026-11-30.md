# 合同产品定制分类

状态：2026-11-30 13:20（北京时间）前后端及迁移 0056 已正式发布；历史产品补入标准值，原有数据核对一致。见 [正式发布记录](order-stage-restart-release-2026-11-30.md)。

- 合同产品表在“品牌型号”和“备注（定制要求等）”之间增加“定制”列。
- 每行使用模板的灰边框选框与蓝底白勾样式，默认不勾选（标准），勾选表示定制。点击整个单元格可切换，键盘 Space / Enter 也可切换。新增、商城方案导入及历史产品均默认标准，已保存的定制选项正常回显。
- 申请草稿、订单确认保存和核验沿用现有权限及版本规则。核验后保持勾选状态并禁用；保存中禁用切换。此分类暂不改变设计、采购、生产等流程。
- 请求字段为 `productLines[].customizationType`，`custom` 对应“定制”，`standard` 对应“标准”。申请草稿完整保留该字段；确认后由 `SalesOrderLine.customization_type` 存储，详情在 `contractDetails.productLines` 中返回。
- 迁移 `0056_salesorderline_customization_type` 为历史产品补入 `standard`，并增加合法值约束。旧客户端更新同一产品行而未提交此字段时，按行 ID 保留原值；非法选项拒绝并回滚。
- 订单 API 增加 `productCustomization` 能力标识。预览连接尚未更新的生产 API 时，确认阶段选为“定制”后保存或生成合同文件会提示保留草稿，防止旧接口静默丢弃选择。正式发布需同步后端与迁移。

## 验证

隔离候选和统一预览均在 1440×900、1024×768 验证选框默认值、整格点击、直接点击选框、键盘切换、未保存保护、保存禁用、保存回显和核验只读。浏览器使用 Mock API 与网络拦截保护，无生产数据写入。

接口回归覆盖申请到确认核验、重新读取、标准默认值、旧客户端兼容、非法值回滚及数据库约束。字段及接口证据见 `.codex-artifacts/order-product-customization-current.json`，整格勾选交互证据见 `.codex-artifacts/order-customization-checkbox-current.json`。
