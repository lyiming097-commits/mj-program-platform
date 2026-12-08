# 剪切全级标识（2026-10-25）

## 范围

- 在右键「剪切」行右侧增加「全级」，复用复制／引用的选项样式；不增加「当前」。
- 普通视图单选、多选，以及个人工作单选、多选统一显示。行标题与「全级」共用现有 `cut` 操作，权限禁用条件保持一致。
- `Ctrl/Cmd+X`、Esc 取消、剪切及粘贴算法不变。仍包含当前位置和递归下级，粘贴成功才移动，不复制任务内容。
- 只修改前端菜单定义，未改服务端、数据库、权限或其他页面样式。

## 验证

- 前端隔离构建通过，仅已有的大 chunk 提示。
- `selection-actions.browser.test.mjs` 的普通树／个人工作两个场景，源码和候选镜像均通过。覆盖任务、标签、混合多选的全级显示和点击、左右同排、禁用状态一致、无「当前」、原剪切标题、Ctrl+X、Esc，及本轮之前的父级菜单等专项。
- 浏览器使用隔离 mock API；准备及取消剪切没有业务写入。测试断言定位剪切状态所在的节点外层，等待状态更新，不更改业务代码适配断言。
- 已人工查看菜单截图。候选截图目录：`/tmp/task-cut-full-UMwxsa/`、`/tmp/task-cut-full-15npT6/`。
- `git diff --check -- apps/task-management` 通过。本轮不跑完整回归。

## 发布

- 隔离目录：`.local/deployments/task-cut-full-20261025-OKcaTP`；保留修改前文件、构建／测试／部署日志及上线前后容器状态。
- 以上线的父级创建版本为基线，只覆盖本轮 `TaskWorkspace.vue` 并构建，避免夹带无关工作树改动。
- 新前端：`mj_program/task-management-frontend:cut-full-20261025-okcatp`，SHA `d0171c7ddb9a68731805f8872107cebe20a579a14a300aa842a9b0ea3ad5d4c1`。
- 资源：`index-CCXECZHB.js`、`index-DsO1gPYK.css`。
- 仅更新前端；原前端镜像保留为 `rollback-cut-full-20261025-okcatp`。后端、worker、数据库不更新，既有迁移只检查、不执行。

2026-10-25 14:21（Asia/Shanghai）部署完成。内外原入口均返回新资源，前端及 ready 健康检查通过；后端、worker、数据库的容器 ID、镜像和启动时间与发布前完全相同。已发布原入口的两个浏览器专项再次通过（API 全 mock），截图目录为 `/tmp/task-cut-full-e3VeUw/`、`/tmp/task-cut-full-TzJcdd/`。临时候选容器已清理，修改前源码和回滚镜像继续保留。
