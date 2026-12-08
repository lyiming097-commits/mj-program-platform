# 模板导出误用方案接口修复

截图中的模板页面向 `/exports/solutions/{模板编号}` 发出请求。普通方案与模板编号独立，生产日志记录了对应的 404；遇到同号方案时，还会错误校验普通方案草稿并报 409。该链路在上一正式版本中已经存在，上次产品行对齐修复没有改动它。

模板现改用 `/exports/solution-templates/{编号}`，在服务端校验模板可见范围及 `solution.export`，读取当前用户的模板草稿并检查模板草稿 revision。复用工作簿生成代码，普通方案使用原接口；导出不创建或修改业务对象。无数据库迁移。

## 验证结果

- 后端 81 项回归通过（71 项模板、权限、草稿、排序及费用回归，另 10 项普通方案导出回归），含四种模板组合、两种字段模式、三种参数、同号方案隔离、个人及公司模板权限、作者草稿隔离和过期 revision。Django check、迁移遗漏检查通过。
- 真实 API 浏览器联调覆盖四种模板组合及两种普通方案，在 1440×960、1920×1080、1024×768、390×844 完成 24 次真实 Excel 下载，编辑数量后导出并刷新回读；独立读取文件确认当前数量 3.5、型号及计算公式保留。后端使用回环地址上的独立 SQLite、合成用户及文件，不访问生产数据。
- 19 类排序及导出浏览器场景通过，包括导出请求对象类型、当前草稿顺序、冻结列、搜索分页、只读、保存失败及冲突保护。手机限制用例首次加载遇到浏览器 `ERR_NETWORK_CHANGED`，单项重跑通过；初次和重跑结果均保留。
- 前端构建及相关文件 `git diff --check` 通过。

证据：[后端回归](backend-regression.log) · [普通方案导出](ordinary-export-regression.log) · [真实联调](integration-results.json) · [文件核对](workbook-checks.json) · [浏览器回归](browser-results.json) · [桌面](desktop.png) · [手机](mobile.png)。合成数据文件：[项目销售模板](project-template.xlsx) · [产品销售模板](product-template.xlsx)。

## 预览及发布边界

统一前端预览：https://oa.hzmaijie.com:4433/__preview/start?app=maijie-mall 。预览继续连接生产 API，并保留正式登录及业务权限。模板导出端点现已随本次发布上线。

本次于 **2026-11-10 17:34:57（北京时间）正式发布**，前后端一起更新，无数据库迁移。正式入口：https://oa.hzmaijie.com:4433/maijie-mall/ 。

- 最终后端镜像通过 PostgreSQL 17 隔离环境的 81 项回归、Django check、迁移遗漏检查及默认入口启动检查；前端镜像构建、nginx 配置及编译后的模板／方案导出分支检查通过。
- 上线后前后端均健康；公网 HTML、入口和方案详情 JS／CSS 与发布镜像一致，新增导出路由和后端全部 Python 源码哈希核对通过。
- 公网 ready 返回 200，匿名身份及模板／普通方案导出请求返回 401；迁移状态、运行环境、挂载、网络及其他运行容器保持一致。
- 数据库、两角色回退镜像及构建源码已备份并校验。发布目录：`.runtime/mall-template-export-release-20261110-093010`；备份目录：`backups/apps/maijie-mall/template-export-20261110-093010`。
- 生产检查为只读检查，未写入生产方案或模板，也未冒用真实用户执行下载；Excel 内容及权限／冲突行为由前述隔离联调和最终镜像回归验证。

发布证据：[上线检查](release-checks.json) · [最终镜像检查](release-candidate-checks.json) · [PostgreSQL 回归](release-backend-regression.log)。
