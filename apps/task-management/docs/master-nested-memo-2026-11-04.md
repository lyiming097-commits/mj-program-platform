# 全部主树：备忘录降为固定末尾分支

状态：用户明确要求部署后，已于 2026-11-04 16:07:40（Asia/Shanghai）完成正式发布与上线验证。

## 展示与业务边界

```text
全部
├─ 自己整理的标签／任务
└─ 备忘录（固定最后，不能改名、删除或移动）
   ├─ 原备忘录内容
   ├─ 其他视图（我创建的）
   │  ├─ 我负责的
   │  ├─ 未分配的
   │  └─ 交办他人的
   └─ 他人交办我的
```

- 保留原备忘录内容、独立写入位置及权限；空备忘录仍保留。
- 两类自动收纳按内部角色识别，改名仍可收纳；普通同名标签及已转任务的标签不误收纳。接入主树直属自动收纳，不重排已经手动嵌入其他分支的存量关系。
- 仅调整“全部”脑图的展示层级。“我的任务”原备忘录同级入口、日期／整周和时间看板保持原行为。
- 自动收纳内任务仍是原私人主树位置，来源、本体／引用、日期规则、携带规则和最后一个引用移除后的兜底回归不变。仍可拖出到普通标签／任务下整理。
- 不把自动收纳变成真正备忘录数据。不新增数据库分类、任务或引用，不运行全员收纳初始化。

## 实现

- `nestPersonalMasterMemo` 在身份筛选之后调整展示结构，避免原备忘录任务被主树身份条件排除，且不放宽外来任务的主动显示范围。
- 复用原固定备忘录节点 ID、权限、折叠记忆和节点样式。它始终位于主树普通分支与新增草稿之后。
- 原逻辑树及写入父级索引保持不变；搜索按真实命名空间判断备忘录，任务定位补展开新显示祖先。
- 自动收纳展示根不提供同级前后拖放，避免把视觉备忘录父级当作真实写入父级；收纳内部节点的整理保留。

## 验证

- `node --test apps/task-management/frontend/src/*.test.js`：359 项通过。
- `personal-master-tree.browser.test.mjs`：incoming／external-created 两组通过。覆盖层级与置底、备忘内容保留与新增 API、禁删、搜索、任务拖出与兜底回归、三类负责人分组及连续新增、展开记忆。
- `personal-memo.browser.test.mjs`：通过。覆盖“我的任务”、日期搜索、备忘录新增／筛选及时间看板原行为。
- 全部浏览器业务接口使用隔离 mock，不写入生产数据。
- Vite 构建通过；仍有既有的大分包提示，本轮不调整打包策略。产物：`/tmp/task-nested-memo-build-qHbeAf`。
- 已查看截图：`/tmp/personal-master-tjnJgX/three-assignee-groups.png`。
- 修改前快照：`/tmp/task-nested-memo-T5ZKgc`。无后端、数据库或生产容器变更。

统一预览：<https://oa.hzmaijie.com:4433/__preview/start?app=task-management>。沿用平台系统管理员登录及原业务权限；预览连接生产 API，手动新增／编辑会真实保存。本次先完成预览，再按用户“部署”指令正式发布。

## 正式发布记录

- 正式入口 `/task-management/workspace/` 不变。发布时间：2026-11-04T08:07:40Z（上海 16:07:40）。
- 发布目录：`backups/apps/task-management/nested-memo-20261104-OBuk35`。以上一版 `assignee-groups-20261104-t3iUUN/build-context` 的冻结源码为基线，仅加入本轮四个业务源码文件、两个测试文件和文档。修改前快照与正式基线逐字节一致；未打入工作区其他未发布修改。
- 前端镜像：`mj_program/task-management-frontend:nested-memo-20261104-v1`，ID `sha256:e3a848b389642b05d07bfe4f65d2e0648c577bd7af23ee59699cbc357236eb1f`。资源：`index-CjQ1tCy6.js`、`index-DC4ro2XU.css`。
- Node 22 候选构建中 359 项单元测试通过；候选静态包与正式原入口分别运行三项浏览器回归，均通过。所有业务 API 使用 mock，不修改真实业务记录。
- 正式原入口 HTML／JS／CSS 与镜像产物逐字节一致。HTML 禁止缓存，哈希资源 immutable；live／ready 均 200，未登录 workspace 返回 401。详见 `public-verification.log`。
- 仅替换任务前端容器；后端、工作服务、数据库及其他平台容器 ID／启动时间保持不变。无迁移、初始化或全员重排。
- 发布前数据库归档经 `pg_restore --list` 验证；SHA-256 `ad4446f85f12da48e7e4b5482dca8568e71434e3a22d2235196bb074d54fac11`。源码归档 SHA-256 `6099590f7d714a2805d30d12563583b94dc3a523974bdfc7ab4980d2efa28f61`。
- 回滚镜像 `mj_program/task-management-frontend:before-nested-memo-20261104-OBuk35` 与 `rollback.override.yaml` 已保留。回退只切前端，不恢复数据库。本次无回滚；隔离静态测试容器验证后移除，备份和镜像保留。
