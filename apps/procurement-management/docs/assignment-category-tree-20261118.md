# 分类采购负责人树形展开

2026-11-18：桌面“采购设置 → 产品与采购分工 → 分类采购负责人”移除“级别”列及层级徽标，保留“分类名称、完整分类路径、采购负责人”三列，通过分类名称缩进体现父子关系。

有下级的分类提供独立的展开／折叠按钮，默认展开。折叠父分类只隐藏后代行，父分类仍可设置负责人；再次展开保留子分类之前的折叠状态。叶分类没有无效折叠按钮。同名分类按稳定分类 ID 隔离，按钮支持 Tab、Enter、Space，并通过 `aria-expanded` 表达状态。

展开状态仅保存在当前组件，不写入业务设置，不触发“未保存修改”；刷新页面恢复默认展开。负责人草稿继续由设置工作区维护，隐藏行不会删除规则。保存失败、版本冲突、重试和保存回读均保留草稿与当前折叠状态。手机沿用原有纵向分类列表，不引入桌面折叠控件。

## 验证

使用隔离 Vite 服务及 mock API 验证，未写入生产配置：

- 7 项定向浏览器测试通过：三列表头及单元格对齐、负责人搜索／清空、父子独立折叠、同名分类隔离、键盘操作与隐藏后代跳过 Tab 顺序、隐藏草稿的冲突与重试、旧系列规则不再显示或提交、旧后端能力提示、保存中禁用及桌面／手机断点切换。
- 检查 1440×900、1024×768 和 390×844；桌面分类、路径和选择器均位于各自单元格，页面无横向溢出。
- 前端单元测试 383 项通过。
- 用 `server.env.docker` 显式配置和隔离源码完成统一构建；候选位于 `backups/build-candidates/procurement-assignment-tree-20261118T044730Z/`。写入前确认 `backups/` 为 `/dev/sda` 的 XFS，UUID 符合平台要求。构建保留既有大包提示。
- 统一预览健康，已实际读取到新增折叠控件及移除级别列后的组件。本次无后端、API 或数据库改动，不需要迁移。

浏览器复现命令（在 App 的 `frontend/` 中执行，`CHROMIUM_PATH` 指向本机 Chromium）：

```bash
node --test --test-concurrency=1 \
  --test-name-pattern='分类树|分类独立|历史系列规则|旧后端|桌面折叠|分类负责人保存' \
  tests/settings-layout.browser.test.mjs
```

截图：[1440px 展开](evidence/settings-ui-level3/assignment-tree-1440.png)、[1024px 展开](evidence/settings-ui-level3/assignment-tree-1024.png)、[1024px 折叠及保存失败草稿](evidence/settings-ui-level3/assignment-tree-collapsed-1024.png)、[手机回归](evidence/settings-ui-level3/assignment-tree-mobile-390.png)。

## 历史系列配置及规则移除

按后续要求，两端分类负责人页面移除“历史系列配置”整个区块及专用名称映射、列表计算和组件参数。公共历史样式仍用于“历史分类配置”，因此保留这部分共用实现。

已核对前后端调用链：该区块没有专属路由或请求，原来直接读取公共设置 `productRules.seriesPurchasers`。现已删除设置默认值、元数据、前端校验及提交和后端系列规则校验、保存与审批回退；负责人仅按三级、二级、一级分类解析。`0086` 迁移删除存量旧规则、清空旧系列默认值并提升设置版本，保留已审批任务和审计快照。详见[旧规则删除记录](assignment-series-rules-removal-20261118.md)。

本轮定向浏览器回归覆盖 1440×900、1024×768、390×844 的区块移除、旧规则不会提交、保存冲突重试和分类草稿保留，以及旧后端缺少新策略标识时的禁止编辑。显式 `server.env.docker` 的统一隔离构建通过，候选为 `backups/build-candidates/procurement-remove-series-rules-20261118T051516Z/`，备份盘挂载检查符合要求。统一预览已读取到最新组件，未正式部署。

截图：[1440px 桌面](evidence/settings-ui-level3/assignment-tree-history-removed-1440.png)、[1024px 桌面](evidence/settings-ui-level3/assignment-tree-history-removed-1024.png)。本轮无新增技术债务、临时妥协或待修复问题。

## 交付边界

仅更新[统一前端预览](https://oa.hzmaijie.com:4433/__preview/start?app=procurement-management)，未正式部署。预览继续连接生产 API，缺少分类资料的后端显示“后端待发布”，不模拟业务保存。

后续正式发布须按现有统一发布流程执行数据库备份、清理迁移和上线核验。扩展验证遇到的开发样例既有问题继续归属 PM-DEV-001 / PM-DEV-002，详细边界见旧规则删除记录。
