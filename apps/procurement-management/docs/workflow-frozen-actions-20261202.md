# 流程节点右侧操作列冻结（2026-12-02）

桌面流程节点将“查看”固定在表格最右侧，“当前操作”固定在其左侧。两列继续使用现有 80px／145px 宽度；横向浏览其他业务列时，表头、筛选行及订单合并单元格同步固定。

## 实现

复用采购 `DataTable`，增加默认值为 0 的 `freezeRight` 选项，按后续列宽计算右侧偏移；流程节点启用最后两列冻结。右侧边界使用公共边框色，正文继续使用原有交替、悬停及选中背景。订单合并、负责人／产品分组、操作权限和事件沿用现状。

仅调整采购桌面表格；无接口、数据库或业务数据变更，保留工作树已有修改。

## 验证

- 更新原流程节点滚动浏览器回归，使用隔离业务夹具，不向正式 API 写入。
- 768／1024／1440px 共 3 项通过，每项覆盖全部、待接收及备料分组，横向起点／中间／末端、纵向滚动、表头筛选对齐、订单双产品合并、操作与执行详情点击，以及详情打开后的列表。
- 显式指定 `server.env.docker`，通过统一入口完成隔离源码构建；保留既有大分块提示。
- 统一预览实际编译内容包含 `freeze-right=2` 和右侧偏移逻辑；匿名预览入口仍返回 401。

截图：[768px](evidence/workflow-frozen-actions-20261202/workflow-768.png)、[1024px](evidence/workflow-frozen-actions-20261202/workflow-1024.png)、[1440px](evidence/workflow-frozen-actions-20261202/workflow-1440.png)。执行摘要及文件摘要见 [verification.json](evidence/workflow-frozen-actions-20261202/verification.json)。

## 交付状态

[统一前端预览](https://oa.hzmaijie.com:4433/__preview/start?app=procurement-management) 使用正式登录、权限及 API。浏览器交互验证使用隔离数据，未使用真实授权会话在生产办理业务。

本次无新增技术债务或临时业务妥协。已完成开发、针对性浏览器验证及构建，待预览确认后再正式发布。
