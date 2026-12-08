# 移除桌面三类采购设置

**后续更新：**用户随后要求同步删除后端配置逻辑，现已完成，手机依赖入口也已移除。下文为首次仅移除桌面入口的历史记录；其中“后端、手机保留”的决定已由[后端清理记录](remove-settings-backend-20261119.md)取代。最新代码与验收以该记录为准，尚未正式发布。

2026-11-19。已移除桌面设置中的“单据与模板”“采购结算”“到货与验收”。仅更新[统一前端预览](https://oa.hzmaijie.com:4433/__preview/start?app=procurement-management)，尚未正式部署。

## 修改范围

- 桌面保留基础资料、产品与采购分工、流程与时效、供应商、账套维护、应用权限设置六类。原三个分类及其子项不再显示或通过旧 URL 打开；沿用无效分类的回退规则进入“基础资料 → 需求类型”，保留有效账套、搜索条件及锚点。
- 删除三个桌面编辑面板、仅供桌面使用的 `ProcurementSettingsTemplates.vue`、`ProcurementSettingsFixedStatuses.vue`，以及模板折叠状态、侦听器、专用提示、样式和废弃测试场景。现有导航、草稿比较和 URL 映射继续复用。
- 手机维持原分组、模板导入/导出及配置入口。共用的模板编辑方法、校验、配置读写和业务接口继续保留，避免删除其他调用者仍使用的能力。

## 后端调用链核对

这三个桌面分类没有独立后端路由，均使用公共 `GET/PUT /settings/global`。本轮没有删除共用配置字段、模型、数据或审计，也没有迁移。

| 共用能力 | 保留原因 |
| --- | --- |
| `orders` 模板及明细配置 | 手机仍维护模板；`settings/purchase_policy.py` 为新采购单读取模板并冻结快照 |
| `finance`、付款/发票/费用字典 | 手机仍使用；`settlement/allocation_services.py` 根据财务规则校验发票匹配和费用分摊，业务表单读取字典 |
| `warehouse` 显示及固定状态 | 手机仍使用；到货、验收及仓储业务继续使用现有状态定义，历史记录保留原值 |
| 公共设置版本、授权、校验及业务投影 | 其余设置和业务均依赖；保存现有可见字段继续提交完整快照 |

## 验证

- [相关单元日志](evidence/remove-settings-sections-20261119/unit.log)：10/10 通过，覆盖目录、旧链接及断点映射、草稿比较和公共接口契约。
- [浏览器日志](evidence/remove-settings-sections-20261119/browser.log)：8/8 通过；其余 16 个与本轮无关场景按名称未运行。检查 1440×900、1024×768、390×844；覆盖剩余分类键盘操作、三类旧链接/刷新/有效条件保留、前进后退、冲突留稿、统一保存、离开确认、手机模板导入/JSON/CSV 导出和跨断点草稿。保存断言逐项核对 `orders`、`finance`、`warehouse` 和四项财务字典未被删除或覆盖。
- 截图已核对：[1440](evidence/remove-settings-sections-20261119/public-desktop.png)、[1024](evidence/remove-settings-sections-20261119/public-compact-desktop.png)、[手机](evidence/remove-settings-sections-20261119/mobile.png)。桌面分类单行、无横向溢出；手机保留原布局。
- 显式使用 `server.env.docker` 的隔离源码构建通过，见[最终构建日志](evidence/remove-settings-sections-20261119/build-final.log)。保留已有大分块提示。未运行后端测试、Django 检查或迁移检查，因为没有后端及模型改动；没有将本轮定向检查称为全量回归。
- 统一预览端口读取导航与工作区组件均为 HTTP 200，代码编译正常；继续连接现有生产 API。浏览器验证拦截 API 并使用隔离会话，没有写入生产业务数据。

## 备份与剩余事项

修改前源码、隔离源码及最终构建位于 `backups/apps/procurement-management/remove-settings-sections-20261119-030444/`，最终产物为 `dist-final/`。写入前确认 `backups/` 为 `/dev/sda` 的 XFS，UUID `b6a8a116-d267-4755-b300-758729d7750b`；未复制生产环境或 Secret 到前端目录，其他工作树修改保留。

无新增技术债务、临时业务或权限妥协。本轮实现完成，剩余 P1 为预览确认后的统一正式发布及上线验证。共用后端保留属于现有手机和业务依赖，不是待删除的冗余代码。
