# 任务脑图优化发布

2026-11-19 07:23:34 UTC（北京时间 15:23:34），用户明确授权后正式发布 `mindmap-performance-20261119-v1`。

## 生效范围

- 任务脑图平移、缩放与卡片场景渲染隔离，避免无关节点更新；大图按视口挂载卡片，保留完整逻辑树、搜索、缩略图及编辑／选中／拖动节点。
- 新建输入不再反复重建整树，尺寸测量合并到动画帧；移动／复制只重建变化分支。同一真实树内移动可连续排队并编辑标题，保留幂等重试、版本冲突暂停及保存后的服务器完整核对。
- 同步此前已确认的应用部门平级规则和公司根节点右键权限入口。公司、部门、自定义视图授权只覆盖实际应用部门；系统部门来源的“包含下级”保留原用途。

以 `department-order-20261119-v1` 的冻结源码为基线，对照当前工作区逐项确认差异，仅合入上述任务前端、两个后台业务文件及对应测试。没有夹带导出项目或其他应用修改。前端、API、timeline worker 三个服务更新，数据库与其他应用未重启；没有新增 migration、生产数据清理、部门初始化或任务重排。

## 备份与构建

发布目录：`backups/apps/task-management/mindmap-performance-release-20261119-JqOSKv/`。

写入前核对 `/dev/sda` 的 XFS，UUID 为 `b6a8a116-d267-4755-b300-758729d7750b`。已保存数据库 custom dump、切换前第二份 dump、附件、上一版镜像、冻结源码及 Compose 快照；数据库归档目录、压缩包与 SHA-256 校验通过。

前端通过统一命令构建，显式加载生产公开配置：

```sh
python3 scripts/frontend-release.py build --app task-management \
  --env-file server.env.docker \
  --source-root /usr/local/mj_program_platform/backups/apps/task-management/mindmap-performance-release-20261119-JqOSKv/build-context \
  --out-dir /usr/local/mj_program_platform/backups/apps/task-management/mindmap-performance-release-20261119-JqOSKv/image-context/dist
```

生产配置预检通过；未将生产 Secret 复制到前端。镜像分别为 `mj_program/task-management-frontend:mindmap-performance-20261119-v1` 和 `mj_program/task-management-backend:mindmap-performance-20261119-v1`，后者供 API／worker 共用。上线通过后同步 `server` 标签。构建保留原有大 chunk 提示。

## 验证

- 冻结源码 495 项前端单测通过。
- 后台相关回归共 399 项，398 项通过；1 项 PostgreSQL 行锁测试在无网络、只读容器的 SQLite 测试环境按原条件跳过。迁移差异为 `No changes detected`；本次无 schema 变更，没有将 SQLite 结果当作 PostgreSQL 迁移演练。
- 候选与正式页面各 8 条模拟 API 浏览器流程通过：日历切换、跨视图引用、全部计划／日期拖入展开、文本脑图剪贴板／恢复、日期／公司树连续移动复制和重试冲突、公司权限入口与权限保存。生产验证只读取正式静态资源，全部业务接口拦截模拟，不写生产测试任务或权限。
- 正式服务均健康，Django check、migrate --check 通过。入口 HTML 和 51 个静态资源与发布产物逐一核对 SHA-256；上一版入口脚本仍可访问。未登录的设置与工作区 API 返回 401。
- API／worker 两个修改文件摘要与候选源码一致，服务挂载不变。只读事务确认应用部门配置仍为 12 项、revision 6、配置及目录顺序一致；发布前后相同。其他平台容器 ID 和启动时间不变。
- 正式产物千节点复验：完整逻辑树 1001 节点，当前视口挂载 42 张卡片、画布 DOM 1408；平移／缩放／选中的合成帧间隔中位数分别为 16.7／16.6／16.6 ms，P95 为 18.4／25.9／17.9 ms，未记录超过 50 ms 的长任务。无页面异常或意外请求。这里只是同一 Chromium 模拟数据的测量，不等同于用户钉钉客户端的 GPU 帧率。证据为 `performance-published.log` 与 `performance-result.json`。

验证准备中的两类环境问题已排除：首次单测通配范围误包含浏览器测试，停止后按明确文件列表运行；后台挂载源码的首次运行未包含镜像内共享认证模块，补充正确 PYTHONPATH 后完成回归。候选个人工作用例首次缺少 `view=personal`，触发预期的视图不匹配保护；补齐用例入口后四项复测通过，其他四项原结果保留，汇总脚本核对八项最终全部通过。正式页面八项一次通过，没有为通过检查修改产品行为或放开权限。

主要证据在发布目录 `evidence/`：`source-delta.txt`、`build.log`、`unit.log`、`backend-tests.log`、`migrations.log`、`candidate-result.json`、`browser-published.log`、`public-assets.json`、`readonly-before.json`、`readonly-after.json`、`cutover.log`、`published-at.txt`。

## 回退

上一正式版为 `department-order-20261119-v1`。本次 `cutover.sh` 保留自动失败回退逻辑，指向 `department-order-release-20261119-hwYquh/release.override.yaml`；实际发布与上线验证已成功。

若需代码回退，在平台发布锁下使用本次 Compose 快照与上一版 override，只重建任务前端、API、worker，并恢复 `server` 镜像标签。本次无 schema 变更，正常代码回退无需恢复数据库，不得覆盖发布后用户写入的数据。不要再次执行已经完成的切换脚本，其旧版本校验会拒绝重复上线。
