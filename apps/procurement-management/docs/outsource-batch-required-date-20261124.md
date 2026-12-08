# 委外登记批量需求日期（2026-11-24）

桌面“车间生产 → 委外加工”在现有分组批量操作栏中增加“批量需求日期”和“应用到已选物料”。复用零部件登记的交互、原生日期输入、`FormField`、禁用说明和提示组件；不增加弹窗或后端接口。

勾选多项待登记委外物料，填写日期，应用后再点击“批量登记委外”。应用仅更新所选且通过原 `canSelectPart` 校验的行；未选行、已登记且未变化的行、已锁定行、库存计划已保存行及内部生产不修改。批量日期本身可留空，不阻挡按原方式逐行填写和登记。应用后每行仍可单独调整；原草稿比较及未保存保护覆盖行日期变更。切换任务、产品或拆分来源时清空批量输入。

办理中、结果待核对、已提交待续办及当前办理范围不可操作时禁用批量日期；无选中项或未填日期时禁用应用按钮并提供原因。手机隐藏新增操作栏，逐行日期和既有登记方式保持原状。

改动范围：

- `frontend/src/components/procurement/TaskFlowProductionForm.vue`
- `frontend/src/styles/production-preparation.css`
- `frontend/tests/production-operation-groups.browser.test.mjs`
- 本文、README 和技术债务核验说明。

验证结果：

- 专项真实组件浏览器 **11/11 通过**。覆盖 768、1024、1440px，键盘应用，多选覆盖，未选／已登记／锁定／库存计划行保护，内部生产隔离，不自动提交，逐行修改后登记，空值／未选／忙碌／待核对／已提交保护，任务切换与编辑历史禁用，390px 手机原布局回归；并复用原分组、折叠、错误定位和提交测试。截图人工核对通过，无桌面横向溢出。
- 显式执行 `python3 scripts/frontend-release.py build --app procurement-management --env-file server.env.docker --source-root .runtime/outsource-batch-date-20261124-022556/source` **通过**。隔离源码未复制生产 Secret；未替换正式产物。
- 全量单元 **422 通过、2 失败**。`disabled-feedback.test.js` 报告生产／装配的 14 处既有禁用说明缺失；`production-coverage.test.js` 导入既有未导出的 `groupIssueInput`。将本次组件和样式恢复为修改前版本的隔离副本重跑，两项均复现相同失败，不将它们计为通过，不更改无关代码或放宽断言。沿用 `PM-TEST-005`、`PM-TEST-003` 记录，正式整合发布前复核。
- 统一预览服务健康，采购预览正在运行；其真实 Vite 组件和样式请求均为 200 且包含新增入口，与本次构建源码一致。没有可用的真实登录会话，本轮用隔离夹具验证交互，未在生产写入测试登记。

证据目录：`.runtime/outsource-batch-date-20261124-022556/`，包含 `browser-final.log`、`unit.log`、`unit-baseline.log`、`build.log`、`preview-verification.json`、三尺寸截图、源码摘要及仅本轮的差异。初轮测试中的两个测试断言问题（内部生产无逐行日期输入、Vue Proxy 不可 structuredClone）已修正，原日志 `browser.log` 保留；最终 11 项完整通过。

修改前源码和验证证据保存到 `backups/apps/procurement-management/outsource-batch-date-20261124-022556/`。写入前已确认 `/dev/sda`、XFS、UUID `b6a8a116-d267-4755-b300-758729d7750b`。无数据库、接口或镜像变更；其他工作树修改保留。

统一预览：<https://oa.hzmaijie.com:4433/__preview/start?app=procurement-management>。沿用正式登录、权限、API 和审计。**尚未正式发布**，待用户预览确认后按采购发布流程执行。

本次无新增业务技术债务，无临时权限、数据完整性或实现妥协。剩余工作是预览确认及正式发布；既有两项测试问题按 P2 后续维护，发布前重新核对冻结版本。批量应用会覆盖所选行原日期，操作后仍可逐行调整并按既有未保存保护离开。
