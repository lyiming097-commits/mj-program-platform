# 移除采购单打印与 PDF 导出

2026-11-23，开发完成，统一前端预览已更新，尚未正式发布。

## 删除范围与依赖

- `PurchaseDetailDrawer.vue` 普通采购分支移除“打印采购单”“导出采购单 PDF”。底栏保留关闭、编辑采购单及采购合同办理。
- 原通用输出处理改为委外单专用处理，先核对单据类型，普通采购不能调用。委外单输出仍调用共享 `order-document.js`，合同输出继续使用 `contract-document.js`；两者有实际桌面调用，予以保留。
- 已核对前后端：这两个操作由浏览器生成画布、打印页和 PDF，没有对应的专用 API、后端服务或路由。`GET/PUT /purchases/{id}/document` 用于独立单据读取、编辑，继续保留。业务数据和审计不变，无模型或迁移变更。
- 保留工作树已有修改，包括此前 Excel 数量格式修复及其他开发中的生产调整。

## 验证

- 7 项采购详情浏览器场景通过：768/1024/1440px 不存在两个按钮，列表来源范围、固定头尾、关闭焦点、合同入口及撤销留稿正常。该旧套件的另外两项委外测试仍使用已移除的混合合同界面，本次未纳入，未计为通过。
- 8 项相关浏览器场景通过：任务和跟进入口、焦点恢复，以及委外长明细分页打印/PDF。
- 9 项相关单元通过：单据与合同字段隔离、来源数量、合同备注及能力兼容。
- 完整单元运行 352 项，333 通过、19 失败。隔离副本仅还原本次输出移除改动后复测，失败列表完全一致，新增失败 0。失败涉及已有生产文件删除后的旧导入、节点断言和 `ProductionDemandDispatch.vue` 禁用说明；本次不改写其他开发中的功能。维护范围归入已有 `PM-TEST-003`，不宣称全量通过。
- 使用显式 `server.env.docker`、隔离源码根目录执行统一前端构建，成功；保留既有大 chunk 提示。
- 统一预览健康，采购模块已编译新逻辑，未登录预览入口返回 401；未向正式业务提交写入请求。未进行真实账号完整办理验收。

隔离源码、构建、截图和原始全量测试/基线日志：`backups/apps/procurement-management/remove-order-output-20261123-075252/`。写入前已核实挂载为 `/dev/sda`、XFS、UUID `b6a8a116-d267-4755-b300-758729d7750b`。代表截图为该目录的 `evidence/purchase-detail-1024.png`。

构建命令：

```bash
python3 scripts/frontend-release.py build --app procurement-management --env-file server.env.docker --source-root backups/apps/procurement-management/remove-order-output-20261123-075252/candidate --out-dir backups/apps/procurement-management/remove-order-output-20261123-075252/dist
```

## 交付状态

[统一前端预览](https://oa.hzmaijie.com:4433/__preview/start?app=procurement-management) 继续使用正式登录、岗位权限与 API。待确认后按既有流程发布；本次未替换生产镜像。无新增技术债务或临时业务妥协。
