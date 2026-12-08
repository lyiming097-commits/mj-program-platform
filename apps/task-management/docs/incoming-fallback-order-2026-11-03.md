# 自动交办分类固定置底

## 范围

截图中的自动“他人交办我的”分类固定排在同级最后。按 `defaultRole=incoming` 识别，不按标题识别；改名继续置底，普通同名标签不受影响。保留当前父级及下级关系，不限制分类内任务整理，不重新执行全员初始化。转换成任务的位置不继续当作自动分类置底。

## 实现

- 前端构树完毕（包括未保存的新建草稿）后，稳定地将自动分类排到当前父级末尾；普通节点相对顺序不变。共用个人工作构树入口，日期和集合使用一致排序，不改变主动／携带显示规则。
- 后端在读出私人结构时仅在内存校正自动分类排序；每次保存再次校正，避免相对拖动和新建节点保存后发生跳位。只调整自动分类的排序值，不移动节点父级、不改任务内容或权限。没有新字段或迁移。
- 空自动分类清理、最后一个引用返回兜底等上次发布行为保持不变。

## 验证与状态

- 前端 344 项逻辑测试通过：`/tmp/task-inbox-last-unit.log`。
- 后端 84 项主树、时序结构、混合节点操作及共享树测试通过：`/tmp/task-inbox-last-backend.log`；覆盖旧位置只读校正、普通同名标签、嵌套分类、隐藏位置、相对拖动与新建同级。
- 生产构建通过：`/tmp/task-inbox-last-build.log`，仅原有大包提示。
- 浏览器主树回归覆盖初次加载、改名、移回兜底、新增草稿、保存及刷新后的置底，日志 `/tmp/task-inbox-last-browser.log`。模拟 API，不操作正式数据。

首次交付先提供统一预览 `https://oa.hzmaijie.com:4433/__preview/start?app=task-management`，没有提前更新正式镜像。用户随后明确要求部署，已按下方记录发布，前后端置底逻辑均已生效。

## 正式发布（2026-11-03）

上海时间 20:30:33 开始切换，20:31:20 三个任务服务健康，原入口 `https://oa.hzmaijie.com:4433/task-management/workspace/` 不变。

- 基于线上 `incoming-fallback-20261103-v1` 的冻结构建输入，仅加入置底实现和对应测试，保留此前引用兜底、底栏裁切等已发布修复。构建前后 Python 依赖与旧线上 `pip freeze` 完全一致。
- 前端 `mj_program/task-management-frontend:inbox-last-20261103-v1`，镜像 ID `sha256:aa87923d2c9d2b15eab7cdb781857cb3b9c5fa5446e8e717b741647e0c7c5f37`。
- 后端和 worker `mj_program/task-management-backend:inbox-last-20261103-v1`，镜像 ID `sha256:9ba206508afd9f42f2aa07ea5027e00b9c604b6a730ecf35d20a1ec0889cce83`。
- 备份目录 `backups/apps/task-management/inbox-last-20261103-OKdTae/`，含源码与构建输入、Compose 快照、构建／测试／发布日志、数据库备份及回滚配置。数据库 `task-management.dump` SHA-256 为 `c2a496758dbdf154899405ecedff76bfa10b225565083e1b595ee25ceecd7486`；已校验归档并完整恢复到隔离 PostgreSQL 17。目录权限 0700。
- 发布镜像在隔离 PostgreSQL 上通过 86 项主树、时序结构、混合操作、共享树及写入并发测试，日志 `postgres-tests.log`。隔离库和正式库迁移检查通过，启动显示无迁移待执行，Django 系统检查无问题。
- 发布镜像及正式地址的四项浏览器回归均通过，覆盖初次加载、改名、新建草稿／保存、拖动、引用移除兜底、刷新置底、引用身份和定位、主管只读以及门户底栏。业务 API 全部模拟，未使用真实用户测试写入。日志 `staged-browser-final.log`、`published-browser.log`。
- 首轮浏览器断言在拖动响应渲染完成前检查空标签，产生时序失败；仅补充等待标签离开画面，未更改业务代码或放宽结果断言。最终测试副本 `verified-personal-master-tree.browser.test.mjs` 保存在备份目录。
- 公网 JS/CSS `index-BVNGp4b1.js`、`index-B6umE9P1.css` 与发布镜像逐字节一致。HTML 保持不缓存，哈希资源保持长期缓存；live／ready 为 200，数据库正常，未登录 workspace 为 401。
- 本次未执行全员初始化或任何批量业务数据操作，不改现有任务、父子关系、负责人和日期。置底旧排序在读取时内存校正、后续正常保存时保持。
- 仅重建任务前端、后端和 worker。对比切换前后 101 个非目标容器的 ID 与启动时间，均无变化。
- 回滚标签 `before-inbox-last-20261103-OKdTae` 保留前后端原镜像，`rollback.override.yaml` 只切换任务系统三个服务，不回灌数据库。
- 已清理临时前端、隔离数据库容器和专用网络；正式备份、快照、日志和回滚镜像保留，可重新恢复演练。
