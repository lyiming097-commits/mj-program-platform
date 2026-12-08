# 采购账套来源修复（2026-11-13）

当前阶段：用户确认发布后，已于 2026-11-13 09:32 UTC 与默认流程节点修复一起正式发布。正式前端镜像为 `workflow-fix-20261113-092830`。本次没有修改接口、数据库结构或生产账套。

预览地址：<https://oa.hzmaijie.com:4433/__preview/start?app=procurement-management>。沿用原登录、预览资格及业务权限；首次访问时启动采购 Vite，使用生产 API。

## 原因与修复

正式业务库账套为空，但选择器在后端返回空列表时回退到源码中的固定六家公司，URL 同步也会补入 `mj`，造成已有账套的错觉。

- 移除业务常量中的固定账套名单，将原型验收需要的数据保留在测试夹具中，正式入口不导入夹具。
- 使用统一校验函数处理下拉、当前选择、URL 和个人偏好。只接受后端返回的启用账套；选择优先级为有效 URL、有效个人偏好、首个启用账套。
- 空库或全部停用时保持未选择，清除 URL 的 `ledgerId`，显示“暂无账套”并禁用选择，提示“请由应用管理员在设置 → 账套维护中新增账套”。加载中和失败分别展示状态。
- “全部账套”保留为只读汇总范围，仅在存在启用账套时提供，不创建账套记录。
- 设置维护完成后复用更新事件刷新目录。当前账套仍有效时保留选择，停用后回退到有效偏好或启用账套，最后一个停用后清空。
- 桌面和手机使用相同数据规则，保留布局、业务权限和未保存保护。公司主体目录继续只用于维护绑定，不自动创建账套。

## 验证

| 检查 | 结果 |
| --- | --- |
| 前端单元测试 | 346 项通过；覆盖空库、全停用、任意 UUID、无效 URL/偏好及写入前校验 |
| 账套浏览器回归 | 9 项通过；覆盖 1440×960、1024×768、390×844 空状态，加载/失败/恢复、偏好与深链、桌面/手机维护生命周期及非管理员权限边界 |
| 既有设置定向浏览器回归 | 5 项通过，12 项按名称筛选跳过；覆盖维护权限、设置分类、嵌入权限草稿和移动设置 |
| 前端生产构建 | 通过；检查 40 个 JavaScript 产物，不含固定六账套名单或原型账套初始化数据 |
| 截图人工核对 | 三种尺寸的空状态、提示与布局已核对 |
| 统一预览与线上只读检查 | 预览健康接口正常，未登录入口返回 401；采购线上镜像健康且保持原版本，生产账套和启用账套均为 0 |

浏览器写操作全部使用隔离浏览器上下文内的 mock API，没有写入生产数据。原有合同默认需方文字仍有“杭州迈杰教育科技有限公司”，它不是账套名单或账套来源，本次未调整合同规则。

验证命令（仓库根目录）：

```bash
npm --prefix apps/procurement-management/frontend test
npm --prefix apps/procurement-management/frontend run build
CHROMIUM_PATH=/home/h3c/.cache/ms-playwright/chromium-1187/chrome-linux/chrome \
  node --test --test-concurrency=1 apps/procurement-management/frontend/tests/ledger-source.browser.test.mjs
CHROMIUM_PATH=/home/h3c/.cache/ms-playwright/chromium-1187/chrome-linux/chrome \
  node --test --test-concurrency=1 \
  --test-name-pattern='账套维护和应用权限|设置分类保留管理员授权边界|嵌入的权限草稿|移动端公共设置' \
  apps/procurement-management/frontend/tests/settings-layout.browser.test.mjs
```

证据和编辑前源码备份：`backups/apps/procurement-management/ledger-source-fix-20261113-083427/`。写入前核实为 `/dev/sda` 的 XFS，UUID `b6a8a116-d267-4755-b300-758729d7750b`。该目录保存源码差异、测试与构建日志、产物检查、线上只读核验和截图。

正式发布备份与证据：`backups/apps/procurement-management/workflow-release-20261113-092830/`。发布前再次核实新盘，保存受影响源码、配置与原前端镜像；从线上源码基线隔离构建，只切换采购前端，保留无关工作树修改。候选镜像的账套及流程浏览器回归 16 项通过，正式站点定向浏览器检查 5 项通过，外部访问的 63 个页面及资源文件与候选一致，匿名 API 仍返回 401，生产账套及启用账套均为 0。正式站点的模拟业务请求使用隔离 mock API，未写入生产业务数据。
