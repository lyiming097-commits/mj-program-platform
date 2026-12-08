# 提议执行稿与标注导出

桌面内部提议详情增加“修改提议”，独立维护当前开发要求并保留原始内容及不可覆盖的修订历史；退回后原提交人重提会设为新的当前执行内容。校方响应及界面不开放内部执行稿、历史或导出能力，手机不新增入口。

原型预览控件区增加“导出标注提议”，固定当前版本与附件，支持提议人、状态、搜索、跨分页选择和默认复制证据。ZIP 包含编程任务、完整记录、版本化 JSON 及可选证据，不打包源码或生成带标注 HTML。当前执行稿是 Agent 的需求依据。

导出界面改为参考采购接单审批的居中弹窗，复用本地 `ProposalDetailDialog` 的外壳、焦点与遮罩关闭能力。内容分为“导出范围”“选择提议”“导出内容”，采用紧凑筛选和可滚动表格，底部固定选择摘要及关闭／取消／导出操作，错误保留在操作栏上方。两端使用相同布局，不改动共享组件或后端导出协议。

BFF 在统一 `workspace/` 及兼容 `school/`、`internal-prototypes/` 前缀增加精确 UUID 白名单：

- `POST proposals/{id}/execution-revisions/`：沿用 JSON／multipart，源端复核当前 revision、附件引用及编辑能力。
- `GET attachments/{id}/proposal-export/`：JSON 候选及能力，仍受项目范围限制。
- `POST attachments/{id}/proposal-export/`：ZIP 二进制流转发，响应 `private, no-store`；不进入 JSON 解析路径。

查看／自动查看的当前内部负责人可以编辑，并仅导出本人当前负责的标注；编辑／管理员在项目访问范围内导出。参与身份不授予项目访问权，源端逐次核验。BFF 不新增数据库模型或迁移。

完整接口、两项源服务迁移、导出格式、后续发布／回退及取消限制见源工程 `/usr/local/mj_prototype_proposal/docs/提议与标注/元素标注与导出/提议执行稿与标注导出.md`；实际生成的 OpenAPI 为同目录 `/usr/local/mj_prototype_proposal/docs/提议与标注/元素标注与导出/提议执行稿与标注导出接口定义.yaml`，Agent 使用说明为 `/usr/local/mj_prototype_proposal/docs/提议与标注/元素标注与导出/在本地源码旁使用标注导出包.md`，验收为 `/usr/local/mj_prototype_proposal/docs/提议与标注/元素标注与导出/提议执行稿与标注导出验收记录.md`。已知 P2 同步打包取消限制记录在源工程根目录 `TECHNICAL_DEBT.md`。

本轮仅源码与隔离验证，未发布生产或更新离线 HTML。统一预览连接生产 API，完整使用需要后续部署源服务迁移、业务后端及 BFF。

- [内部端统一预览](https://oa.hzmaijie.com:4433/__preview/start?app=prototype-management)
- [校方／独立后台统一预览](https://oa.hzmaijie.com:4433/__preview/start?app=prototype-proposal)
