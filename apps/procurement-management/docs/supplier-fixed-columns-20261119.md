# 供应商详情移除“更多列”和“更多筛选”

> 发布状态更新：2026-11-19 15:44:22（北京时间）已随 `all-pending-20261119-072403` 正式上线。下文开发阶段的“仅预览／未发布”和发布待办为历史状态，以[正式发布记录](deployment-all-pending-20261119-072403.md)为准。

2026-11-19。本轮只更新统一前端预览，尚未正式发布；未修改生产数据、后端 API、数据库结构或运行镜像。

## 实现

- 采购订单、供货关系、往来流水、商务约定四个桌面页签统一移除“更多列”“更多筛选”，删除共用的 `SupplierTableViewOptions.vue`、展开状态、条件分支和专用样式。
- 全部列按原展开后的顺序固定展示。已付、未开票、来源账套、指标，以及供货关系的价格日期、关系类型、来源和备注不再折叠。
- 沿用现有宽表横向滚动、冻结列、操作列、分页和表头筛选。供货关系筛选仍使用原 URL 参数，清空、刷新及前进后退可以恢复条件；原有编辑、权限、版本冲突与未保存保护保留。
- 两个控件仅控制前端展示，没有专用请求、后端路由或服务。现有供货关系查询和筛选继续供表头及其他页面使用，因此不删除公共查询能力。
- 手机列定义、入口、表单与交互保持原状；保留工作树其他修改。

## 验证

- 16 项相关单元测试通过：表格筛选、范围筛选及物料供应商领域逻辑。
- 37 项供应商浏览器用例通过，覆盖 1440／1024 桌面和 390 手机、四个页签列顺序与表头筛选、横向滚动冻结列、固定分页、导出、旧后端能力保护、详情加载与重试、身份切换、版本冲突留稿和未保存保护。
- 最终补充供货关系的供货类型、状态、来源筛选及清空、浏览器前进后退断言，对应既有用例单独复验通过；参考价、价格日期、备注参数和刷新恢复均通过。以上浏览器 API 全部拦截至隔离模拟，不写生产数据。
- 通过仓库构建入口显式指定 `server.env.docker`，在冻结源码中完成生产配置构建。保留已有大分块提示；构建实现文件与当前源码一致。
- 统一预览实际编译的两个组件返回 200，均不再包含旧控件或展开状态；公网匿名入口仍返回 401，继续沿用原登录和权限。

## 源码与证据

`backups/apps/procurement-management/supplier-fixed-columns-20261119-050849/`

写入前核实 `backups/` 位于 `/dev/sda` 的 XFS，UUID 为 `b6a8a116-d267-4755-b300-758729d7750b`。目录保存修改前源码、冻结构建源码、产物、差异、预览核对、日志及截图。

- 日志：`evidence/browser.log`、`evidence/supply-filter-final.log`、`evidence/unit.log`、`evidence/build.log`。
- 桌面截图：`evidence/fixed-{orders,supplies,records,agreements}-{1440,1024}.png`；手机截图：`evidence/verified-mobile-390.png`、`evidence/header-filters-mobile-regression.png`。
- 核对：`evidence/change.patch`、`evidence/preview-verification.json`、`mount.json`。

构建命令：

```bash
python3 scripts/frontend-release.py build --app procurement-management \
  --env-file server.env.docker \
  --source-root "$PWD/backups/apps/procurement-management/supplier-fixed-columns-20261119-050849/source" \
  --out-dir "$PWD/backups/apps/procurement-management/supplier-fixed-columns-20261119-050849/dist"
```

## 交付边界

[统一预览](https://oa.hzmaijie.com:4433/__preview/start?app=procurement-management)已更新，继续连接生产 API。剩余工作是用户确认预览后的统一正式发布和上线核验，按根 AGENTS.md 执行；本次未发布其他应用或采购待发布版本。

无新增技术债务或临时妥协。全部列展示后，宽表需要横向滚动，这是已确认的展示方式；未增加业务风险或权限例外，既有技术债务保持原状态。
