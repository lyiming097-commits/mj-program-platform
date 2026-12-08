# 车间排单嵌入导航修复（2026-11-26）

**正式状态：2026-11-26 15:44:17（北京时间）已纳入 `all-pending-20261126-070929` 配套发布。** 详见[正式发布记录](deployment-all-pending-20261126-070929.md)；下文测试和预览描述保留开发时点事实。

采购内点击“任务单”时，生产排程发送的 `apsTaskMode=sheet` 被两端旧嵌入参数白名单过滤，URL 未改变，页面仍采用总任务默认视图。此次同步更新采购承载端和生产排程桥接端，沿用公开嵌入协议 v1，不复制业务页面，不修改后端、数据库、权限或生产数据。

## 修复范围

- 补齐 `apsTaskMode`、`apsMaster`、`apsMasterPage`、`apsMasterSize`、`apsMasterScope`，支持总任务／任务单切换、总任务详情、子单分页与每页条数、指定总任务的关联甘特。
- 补齐 `apsCalendarView`、`apsCalendarDate`，保留甘特周／双周／月及日期定位，避免切换时间段或刷新时丢失日期。
- 新增字段按枚举、UUID、正安全整数、合法每页数量及真实日期校验；无效值移除，仍过滤无关参数，保留同源、窗口、实例、消息编号和旧视图归一规则。
- 手动切换外层任务列表／甘特页签时清除旧总任务详情、子单分页、明细和总任务甘特范围；从详情“查看关联甘特”时保留目标总任务。未保存、提交及原权限保护沿用原链路。
- 两应用仅通过公开协议通信，没有运行时跨 App 源码引用；手机和独立生产排程入口保持原布局和原业务判断。

完整字段契约见[生产排程嵌入协议 v1](../../production-scheduling/docs/procurement-embed-v1.md)。

## 验证

冻结隔离候选包含两应用前端、共享控件和必要构建辅助模块，共 1,107 个输入文件。使用该候选显式指定 `server.env.docker`、通过统一 `frontend-release.py build` 分别完成两个生产配置构建，再以两份最终产物运行浏览器回归。

- 10 项协议单元检查通过：新增参数在初始 iframe、子页消息、外层目标、RPC、canonicalPath 中保留；枚举、UUID、页码、每页数量及日期非法值拒绝；既有远程地址、非法页面、消息身份、重复及过期请求保护继续通过。
- 7 项最终构建浏览器回归全部通过，无跳过：1440／1024／768px 的总任务／任务单切换、单 iframe、单次查询、深链刷新及前进后退；总任务详情、23 张子单的第二页／50 条分页、打开子单返回及详情刷新；关联甘特的总任务查询范围、双周日期和下一时间段恢复；手动切页清理范围；草案离开取消／放弃；独立生产排程及嵌入白名单拒绝。
- 前端源码专项首次 6/7，失败为新测试使用了错误的“每页条数”控件定位；改用既有“每页数量／每页 50”后定向 1/1 通过。最终产物完整 7/7 通过，未降低断言或改动业务控件。
- 两应用生产配置隔离构建通过。采购保留原有大分块提示，没有新增分包调整。
- 预览两个 Vite 服务均提供新增参数模块，健康接口为 200；匿名进入两应用预览仍为 401。未切换正式镜像。

浏览器中的认证和全部业务 API 请求都由 Playwright 拦截，使用隔离模拟响应；未向生产 API 提交任何测试写入。真实白名单用户会话的预览确认仍由用户完成。

候选冻结后并行工作修改了采购订单文档相关文件，已完整保留；本轮构建和最终浏览器证据针对冻结候选，修复涉及的三份运行源码及相关协议测试与候选一致，不将其他并行修改计入本轮验收范围。

## 证据与交付

初始受影响源码备份、候选、两份构建产物、日志及截图位于新盘：

`backups/apps/procurement-management/scheduling-embed-fix-20261126-064827/`

写入前已确认 `/dev/sda`、XFS、UUID `b6a8a116-d267-4755-b300-758729d7750b`。

- `evidence/unit.log`：10/10 协议检查。
- `evidence/browser-candidate.log`、`evidence/candidate/navigation-results.json`：7/7 最终产物浏览器及请求记录。
- `evidence/candidate/task-mode-1440.png`、`task-mode-1024.png`、`task-mode-768.png`：任务单界面截图。
- `evidence/build-procurement.log`、`build-production.log`：显式生产配置构建。
- `evidence/preview-procurement.js`、`preview-production.js`、`verification.json`：预览资源及最终核验。

两应用统一预览已更新：[采购](https://oa.hzmaijie.com:4433/__preview/start?app=procurement-management)、[生产排程](https://oa.hzmaijie.com:4433/__preview/start?app=production-scheduling)。预览仍连接正式 API 和真实业务权限。

无新增技术债务或临时业务妥协。两应用前端已按生产排程桥接端、采购承载端顺序配套正式发布；本项没有后端、worker 或数据库迁移需求。真实授权会话交互验收仍待完成。
